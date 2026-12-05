# Hand Gesture Media & Volume Control

Real-time webcam hand-gesture controller for Windows that adjusts system master volume, toggles Play/Pause, and skips forward/backward in YouTube using MediaPipe hand tracking, OpenCV, and `pycaw`.

## Gestures

| Gesture | Action | Notes |
| --- | --- | --- |
| **Index + Thumb** (pinch / spread) | Adjust system volume (`0%`–`100%`) | Normalized by hand size so it works at different distances from the camera |
| **Middle + Thumb** (tap) | Play / Pause media | Sends the system-wide `playpause` media key |
| **Ring + Thumb** (tap) | Skip **+10s forward** in YouTube | Sends `l` (auto-focuses a visible YouTube browser window if needed) |
| **Pinky + Thumb** (tap) | Skip **-10s backward** in YouTube | Sends `j` (auto-focuses a visible YouTube browser window if needed) |

## Features

- **Real-time master volume control** via Windows Core Audio (`pycaw`) with exponential smoothing to prevent jitter.
- **Cross-trigger protection**: Selects only the closest tapping finger to the thumb with hysteresis and cooldown, and locks volume updates during finger taps so volume stays steady.
- **Visual feedback**: Mirrored webcam feed (`cv2.flip`), hand skeleton overlay, color-coded fingertip markers, live vertical volume bar (`0%`–`100%`), action banners, and FPS display.
- **Always-on-top mini window**: Keeps the camera window visible over your browser while you watch videos.

## Requirements

- **OS**: Windows (uses `pycaw` and Win32 window management via `ctypes`)
- **Hardware**: Working webcam
- **Python**: 3.10+ recommended

Python packages used in `volume_control.py`:
- `opencv-python`
- `mediapipe`
- `numpy`
- `pyautogui`
- `pycaw`

## Setup & Usage

1. Clone the repository:
   ```powershell
   git clone https://github.com/anirbanlovestocode/Hand-Gesture-Media-Volume-Control.git
   cd Hand-Gesture-Media-Volume-Control
   ```

2. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies:
   ```powershell
   pip install opencv-python mediapipe numpy pyautogui pycaw
   ```

4. Run the application:
   ```powershell
   python volume_control.py
   ```

5. Press `ESC`, `Q`, or click the window close button to quit.

## Tips & Tuning

- **Audio output device**: Connect headphones or Bluetooth speakers *before* starting the script, as it binds to the default playback device at launch.
- **YouTube seeking**: Keep YouTube open in a visible browser window; tapping **Ring + Thumb** (`l`) or **Pinky + Thumb** (`j`) skips 10 seconds forward or backward.
- **Sensitivity tuning**: Adjust the constants near the top of `volume_control.py` (`MIN_PINCH_RATIO`, `MAX_PINCH_RATIO`, `VOLUME_SMOOTHING`, `TAP_THRESHOLD`, `TAP_RELEASE_THRESHOLD`, `TAP_COOLDOWN`) to match your hand size and preference.
