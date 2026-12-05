import ctypes
import math
import time

import cv2
import mediapipe as mp
import numpy as np
import pyautogui
from pycaw.pycaw import AudioUtilities

WINDOW_NAME = "Hand Media & Volume Control"

# Normalized pinch range: ratio = distance(thumb_tip, index_tip) / distance(wrist, middle_mcp).
# Scale-invariant so it works consistently at different distances from the camera.
MIN_PINCH_RATIO = 0.22
MAX_PINCH_RATIO = 1.25
VOLUME_SMOOTHING = 0.25

# Finger-to-thumb tap thresholds (hysteresis + cooldown prevent double-triggers).
TAP_THRESHOLD = 0.26
TAP_RELEASE_THRESHOLD = 0.36
TAP_COOLDOWN = 0.45
ACTION_BANNER_SECONDS = 1.0

pyautogui.FAILSAFE = False


def show_window_windows(window_name: str) -> None:
    """Ensure the OpenCV window is visible and brought forward on Windows."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, window_name)
        if hwnd:
            SW_RESTORE = 9
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def focus_youtube_if_self_focused(window_name: str) -> None:
    """If our OpenCV window currently holds focus, hand focus to a YouTube window."""
    try:
        user32 = ctypes.windll.user32
        own_hwnd = user32.FindWindowW(None, window_name)
        fg_hwnd = user32.GetForegroundWindow()
        if not own_hwnd or fg_hwnd != own_hwnd:
            return

        matched_hwnd = ctypes.c_void_p(0)
        enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd) or hwnd == own_hwnd:
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if "youtube" in buf.value.lower():
                matched_hwnd.value = hwnd
                return False
            return True

        user32.EnumWindows(enum_proc_type(callback), 0)
        if matched_hwnd.value:
            SW_RESTORE = 9
            if user32.IsIconic(matched_hwnd.value):
                user32.ShowWindow(matched_hwnd.value, SW_RESTORE)
            user32.SetForegroundWindow(matched_hwnd.value)
            time.sleep(0.05)
    except Exception:
        pass


def open_webcam(camera_index: int = 0) -> cv2.VideoCapture:
    """Open the webcam, preferring DirectShow on Windows for faster startup."""
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    if cap.isOpened():
        ok, frame = cap.read()
        if ok and frame is not None:
            return cap
        cap.release()

    return cv2.VideoCapture(camera_index)


def get_audio_device():
    """Return the default Windows speaker device for master volume control."""
    return AudioUtilities.GetSpeakers()


def trigger_play_pause() -> None:
    """Send system-wide media Play/Pause key event."""
    pyautogui.press("playpause")


def trigger_youtube_seek(forward: bool, window_name: str) -> None:
    """Skip 10s forward ('l') or 10s backward ('j') in YouTube."""
    focus_youtube_if_self_focused(window_name)
    pyautogui.press("l" if forward else "j")


def main() -> None:
    audio_device = get_audio_device()
    if audio_device is None:
        raise RuntimeError("No default speaker device found.")

    current_volume = float(audio_device.volume_percent)
    smoothed_volume = current_volume

    webcam = open_webcam(0)
    if not webcam.isOpened():
        raise RuntimeError("Could not open webcam (index 0).")

    mp_hands = mp.solutions.hands
    mp_drawing = mp.solutions.drawing_utils
    hands_detector = mp_hands.Hands(
        static_image_mode=False,
        max_num_hands=1,
        min_detection_confidence=0.7,
        min_tracking_confidence=0.7,
    )

    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    cv2.resizeWindow(WINDOW_NAME, 640, 480)
    cv2.setWindowProperty(WINDOW_NAME, cv2.WND_PROP_TOPMOST, 1)

    window_shown = False
    prev_time = time.time()
    failed_reads = 0

    tap_latched = {"middle": False, "ring": False, "pinky": False}
    last_action_time = 0.0
    last_action_label = ""
    last_action_color = (255, 0, 255)

    try:
        while True:
            ok, image = webcam.read()
            if not ok or image is None:
                failed_reads += 1
                if failed_reads > 30:
                    raise RuntimeError("Webcam stopped returning frames.")
                continue
            failed_reads = 0

            # Mirror image so left/right hand movement matches the screen naturally.
            image = cv2.flip(image, 1)
            frame_height, frame_width, _ = image.shape

            rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            output = hands_detector.process(rgb_image)
            hands = output.multi_hand_landmarks

            hand_detected = False
            pinch_active = False
            active_tap_finger = None
            now = time.time()

            if hands:
                hand_detected = True
                hand = hands[0]
                mp_drawing.draw_landmarks(
                    image,
                    hand,
                    mp_hands.HAND_CONNECTIONS,
                )

                landmarks = hand.landmark
                pts = {
                    idx: (
                        int(landmarks[idx].x * frame_width),
                        int(landmarks[idx].y * frame_height),
                    )
                    for idx in (0, 4, 8, 9, 12, 16, 20)
                }

                x0, y0 = pts[0]
                x9, y9 = pts[9]
                x_thumb, y_thumb = pts[4]
                x_index, y_index = pts[8]
                cx, cy = (x_thumb + x_index) // 2, (y_thumb + y_index) // 2

                hand_scale = math.hypot(x9 - x0, y9 - y0)

                if hand_scale > 15:
                    index_ratio = math.hypot(x_index - x_thumb, y_index - y_thumb) / hand_scale
                    tap_ratios = {
                        "middle": math.hypot(pts[12][0] - x_thumb, pts[12][1] - y_thumb) / hand_scale,
                        "ring": math.hypot(pts[16][0] - x_thumb, pts[16][1] - y_thumb) / hand_scale,
                        "pinky": math.hypot(pts[20][0] - x_thumb, pts[20][1] - y_thumb) / hand_scale,
                    }

                    for finger, ratio in tap_ratios.items():
                        if ratio >= TAP_RELEASE_THRESHOLD:
                            tap_latched[finger] = False

                    # Select only the closest tap finger to the thumb to prevent cross-triggers.
                    closest_finger, closest_ratio = min(tap_ratios.items(), key=lambda item: item[1])

                    if (
                        closest_ratio <= TAP_THRESHOLD
                        and closest_ratio < index_ratio
                    ):
                        active_tap_finger = closest_finger
                        if (
                            not tap_latched[closest_finger]
                            and (now - last_action_time) >= TAP_COOLDOWN
                        ):
                            if closest_finger == "middle":
                                trigger_play_pause()
                                last_action_label = "PLAY / PAUSE"
                                last_action_color = (255, 0, 255)
                            elif closest_finger == "ring":
                                trigger_youtube_seek(forward=True, window_name=WINDOW_NAME)
                                last_action_label = "+10s FORWARD >>"
                                last_action_color = (0, 200, 255)
                            elif closest_finger == "pinky":
                                trigger_youtube_seek(forward=False, window_name=WINDOW_NAME)
                                last_action_label = "<< -10s BACKWARD"
                                last_action_color = (255, 220, 0)

                            tap_latched[closest_finger] = True
                            last_action_time = now

                    # Lock volume while any tap gesture is engaged so volume doesn't drift.
                    tap_engaged = any(tap_latched.values()) or (
                        closest_ratio <= TAP_RELEASE_THRESHOLD and closest_ratio < index_ratio
                    )
                    if not tap_engaged:
                        target_volume = float(
                            np.interp(
                                index_ratio,
                                [MIN_PINCH_RATIO, MAX_PINCH_RATIO],
                                [0.0, 100.0],
                            )
                        )
                        smoothed_volume = (
                            VOLUME_SMOOTHING * target_volume
                            + (1.0 - VOLUME_SMOOTHING) * smoothed_volume
                        )
                        rounded_volume = round(smoothed_volume)

                        if abs(rounded_volume - round(current_volume)) >= 1:
                            audio_device.volume_percent = float(rounded_volume)
                            current_volume = float(rounded_volume)

                    pinch_active = index_ratio <= MIN_PINCH_RATIO + 0.05

                # Finger tip markers: Thumb (Red), Index (Yellow), Middle (Magenta), Ring (Orange), Pinky (Cyan)
                cv2.circle(image, pts[4], 9, (0, 0, 255), cv2.FILLED)
                cv2.circle(image, pts[8], 9, (0, 255, 255), cv2.FILLED)
                cv2.circle(image, pts[12], 9, (255, 0, 255), cv2.FILLED)
                cv2.circle(image, pts[16], 9, (0, 165, 255), cv2.FILLED)
                cv2.circle(image, pts[20], 9, (255, 255, 0), cv2.FILLED)

                vol_line_color = (0, 100, 255) if pinch_active else (0, 255, 0)
                cv2.line(image, pts[4], pts[8], vol_line_color, 3)
                mid_color = (0, 0, 255) if pinch_active else (255, 200, 0)
                cv2.circle(image, (cx, cy), 8, mid_color, cv2.FILLED)

                tap_landmark_map = {
                    "middle": (12, (255, 0, 255)),
                    "ring": (16, (0, 165, 255)),
                    "pinky": (20, (255, 255, 0)),
                }
                if active_tap_finger in tap_landmark_map:
                    tip_idx, tip_color = tap_landmark_map[active_tap_finger]
                    cv2.line(image, pts[4], pts[tip_idx], tip_color, 4)
            else:
                for finger in tap_latched:
                    tap_latched[finger] = False
                # Sync displayed bar with external volume changes when no hand is visible.
                current_volume = float(audio_device.volume_percent)
                smoothed_volume = current_volume

            # Draw volume bar and percentage readout.
            display_vol = int(round(current_volume))
            bar_x1, bar_x2 = 25, 50
            bar_top, bar_bottom = 105, min(360, frame_height - 45)
            bar_fill_y = int(np.interp(display_vol, [0, 100], [bar_bottom, bar_top]))

            cv2.rectangle(image, (bar_x1, bar_top), (bar_x2, bar_bottom), (255, 255, 255), 2)
            cv2.rectangle(image, (bar_x1, bar_fill_y), (bar_x2, bar_bottom), (0, 255, 0), cv2.FILLED)
            cv2.putText(
                image,
                f"{display_vol}%",
                (18, bar_bottom + 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2,
            )

            fps = 1.0 / max(now - prev_time, 1e-6)
            prev_time = now

            if last_action_label and (now - last_action_time) <= ACTION_BANNER_SECONDS:
                cv2.putText(
                    image,
                    last_action_label,
                    (max(80, frame_width // 2 - 150), 110),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    last_action_color,
                    3,
                )

            status_text = (
                "Index:Vol | Mid:Play/Pause | Ring:+10s | Pinky:-10s"
                if hand_detected
                else "Show Hand: Vol | Play/Pause | +10s | -10s"
            )
            status_color = (0, 255, 0) if hand_detected else (0, 200, 255)
            cv2.putText(image, status_text, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.56, status_color, 2)
            cv2.putText(
                image,
                f"FPS: {int(fps)} | ESC or Q to quit",
                (16, 58),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (220, 220, 220),
                1,
            )

            cv2.imshow(WINDOW_NAME, image)
            if not window_shown:
                show_window_windows(WINDOW_NAME)
                window_shown = True

            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q"), ord("Q")):
                break
            if cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        hands_detector.close()
        webcam.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
