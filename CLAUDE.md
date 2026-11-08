# ES3C40P touchscreen hub

PlatformIO + Arduino firmware for the LCDWIKI ES3C40P: 4.0" 480x320 IPS (ST7796S) with capacitive
touch, ESP32-S3 (16 MB flash, 8 MB OPI PSRAM). A tile menu (3 x 2 per page, swipe between pages)
with Weather (Open-Meteo), SD Image Viewer, Wi-Fi Scanner, Environment Sensor, Microphone Test,
Wi-Fi, Battery Test and Battery Curves screens, a startup chime, and 5-minute sensor logging to
`/sensor_log.csv` on the SD card.

## Code layout

- `src/main.cpp`: `setup()` starts the hardware; `loop()` calls `handleTouch()` (in `app.cpp`),
  which passes taps and swipes to the current screen.
- `include/pins.h`: every pin and I2C address.
- `src/hardware/`: one file pair per part (board, touch, battery, env_sensor, audio, sd_storage).
  Plain functions, with private state in an unnamed namespace in the `.cpp`.
- Audio runs in its own FreeRTOS task on core 0 (loop() and all drawing are on core 1): callers
  queue a job (`startRecording`, `startPlayback`, `playStartupChime`, `playKeyClick`), poll `audioBusy()`, and
  call `stopAudio()` before freeing a buffer the task is using. Never draw from the audio task.
  Its stack is 8 KB: at 4 KB only 104 bytes were ever left and it overflowed now and then. Check
  `uxTaskGetStackHighWaterMark()` after adding stack buffers to any task.
- `src/net/`: `wifi_connection`, `saved_networks` and `weather_client` (fetches data, never draws;
  the download runs in its own task on core 0 so the weather screen can time out after 20 s).
- `WiFiClientSecure::setTimeout()` takes seconds, not ms (HTTPClient's takes ms); the TLS
  handshake defaults to 120 s, so set `setHandshakeTimeout()` too.
- Wi-Fi: at boot a background scan (finished by `updateWifi()` in `loop()`) joins the home network
  from `wifi_secrets.h` if in range, else the most recent saved one. If none works, the menu opens
  `wifiScreen` once; the menu's Wi-Fi tile opens it any time. Networks
  joined there are saved to NVS (`Preferences`, namespace `wifi`, up to 5, passwords unencrypted).
- `keyboardScreen.open(title, text, masked, maxLength, onDone)` is a reusable on-screen keyboard;
  `onDone(accepted, text)` must show the next screen.
- `src/ui/ui.*`: the shared `display` object, `drawHeader()`, `Button`, `drawButton()`,
  `drawSmoothCentre()`. `src/ui/icons.*`: menu icons drawn from shapes onto the screen or a sprite.
- `drawHeader(title)` draws the top row on every screen but the keyboard: name, Wi-Fi meter, SD and
  battery icons (top right, x 340-462), kept current by `updateStatusIcons()` in `loop()` until the
  next screen change. With a title the line is at y 78; `drawHeader(nullptr)` (the menu) puts it at y 46.
- `src/ui/picture.*`: `drawPicture()` fits a JPEG from the SD card into a box. Pictures bigger
  than the box are decoded at 1/2-1/8 into PSRAM, box-filtered down, and saved as raw RGB565 to
  `/.thumbs/<name>.bin` (header holds the source size and date, so a replaced file is redone).
- `src/screens/`: `Screen` base class (`enter`, `draw`, `onTap`, `update`, `leave`) and one class
  per menu option, each with a global instance (`weatherScreen`, ...). `src/app.*` switches screens.
- New menu option: add a screen class, then one line in `menuItems` in `menu_screen.cpp` (label,
  icon, colours, screen); every six items add a page, with dots, swiped by sliding a PSRAM sprite.
- Taps normally fire when the finger lands. A screen whose `usesSwipes()` returns true gets them on
  release instead (moved under 20 px), plus `onSwipe(-1/1)` for a mostly sideways move of 60+ px.
- Use one `Button` for both drawing and tap testing so they can't drift apart.
- GitHub Actions (`.github/workflows/build.yml`) compiles every push with the example secrets.

## Build, upload, monitor

- Toolchain: Arduino-ESP32 2.0.17 (ESP-IDF 4.4), compiled as C++11: no generic (`auto`) lambda
  parameters; use `std::function`. I2S uses the legacy `driver/i2s.h` API.
- `pio` lives in `%USERPROFILE%\.platformio\penv\Scripts\` (not on PATH).
- Upload: `pio run -t upload --upload-port COM3`. The board is on COM3 via the S3's native USB
  (VID 303A, PID 1001).
- A running PlatformIO Serial Monitor holds COM3 and makes uploads fail with "Access is denied";
  close it (or stop the `platformio device monitor` process) first.
- Serial is 115200 over USB CDC. Boot messages print ~0.5 s after reset, so a reader must reopen the
  port immediately after resetting (RTS pulse) to catch them.
- USB unresponsive: hold BOOT, tap RESET, release BOOT, then upload.
- `include/User_Setup.h` is the TFT_eSPI config; `scripts/patch_tft_setup.py` copies it into the
  library before every build. Edit display settings there, never in `.pio/libdeps`.
- Partition table is `default_16MB.csv` (6.25 MB app slots, 3.4 MB filesystem).

## Pin map

| Function | GPIO / address |
|---|---|
| Display SPI (80 MHz) | CS 10, DC 46, SCK 12, MOSI 11, MISO 13; backlight 45 (high = on, PWM-capable); reset = chip reset |
| Touch FT6336U, I2C 0x38 | SDA 16, SCL 15, RST 18, INT 17 |
| I2C bus (shared) | 16/15: touch 0x38, ES8311 codec 0x18, BMP280 sensor 0x76 on the I2C header |
| Audio ES8311 + I2S | MCLK 4, BCLK 5, LRCK 7, data out 8 (to codec DSDIN), data in 6 (from codec ASDOUT) |
| Speaker amp FM8002E | enable 1, LOW = on |
| microSD (SDIO 4-bit, 40 MHz; falls back to 1-bit) | CLK 38, CMD 40, D0 39, D1 41, D2 48, D3 47 |
| WS2812B RGB LED | 42 |
| Battery ADC | 9 (divider: volts = reading x 2) |
| BOOT button | 0 |
| Free expansion pins | 2, 3, 14, 21 |
| UART header | TX 43, RX 44 |

## Things learned the hard way

- An async `WiFi.scanNetworks(true)` is reported as `WIFI_SCAN_FAILED` by `scanComplete()` once
  20 x max_ms_per_chan (6 s) pass, but a full scan here takes ~6.6 s and does finish.
  `backgroundScanRunning()` waits up to 15 s instead; starting another scan over the still-running
  one returns 0 networks. Blocking scans wait 10 s and are fine.
- `WiFi.persistent(false)` must be called before `WiFi.mode()`, or every `WiFi.begin()` is also
  written to the radio's own flash config.

- Raw touch Y is screen X and raw touch X is (319 - screen Y) in rotation 1; `readTap()` does the
  conversion. It was once mirrored, which full-width buttons hid.
- Touch INT does not stay low while touched: it pulses low for <1 ms about every 10 ms and sends
  nothing on release. Use the FALLING-edge interrupt (`onTouchInterrupt` sets `touchDataReady`) and
  treat 40 ms without a pulse as release. Polling the pin misses most pulses.
- The ESP32-32E / E32R40T documentation pack in the vendor folder is for a different board (original
  ESP32, XPT2046 resistive touch, CH340); its pin numbers do not apply here. The ES3C40P references are
  `4.0inch_IPS_ESP32-S3_ES3C40P_User_Manual.pdf` and `ESP32s3.pdf` (pin table pp. 9-12).
- Built-in TFT_eSPI fonts have no degree sign. Smooth fonts are generated with
  `scripts/make_smooth_font.py FONT.ttf SIZE NAME [--chars ...] [--weight N]` into `include/fonts/`
  and drawn with `drawSmoothCentre()`, which loads and unloads the font around each string; a loaded
  smooth font replaces built-in font numbers, so always unload before using `drawString(..., font)`.
  Smooth text blends against a known background colour (currently always black).
- Smooth fonts cost ~7-14 ms per line; a full-screen fill is ~34 ms at 80 MHz SPI.
- Display DMA (`initDMA()` in `beginDisplay()`, `pushImageDMA()` in `picture.cpp`) crashed on the
  first transfer in TFT_eSPI 2.5.43 (its S3 DMA callback writes to address 0x30);
  `scripts/patch_tft_setup.py` patches that line before every build. DMA only pays off for strips
  of whole rows (cached thumbnails 16% faster); per-16x16 JPEG block it was 10-20% slower. Wrap
  DMA in `startWrite()`/`endWrite()` and `dmaWait()` before any ordinary drawing.
- The sensor on this unit is a BMP280 (no humidity), not a BME280.
- Battery (TP4054 charger; its status pin isn't wired to a GPIO): with no battery the pin reads
  ~4.13 V, same as a full cell, but in a ~25 ms sawtooth (readings 1 ms apart correlate 0.75; with
  a battery 0.00-0.04). `batteryConnected()` tests that every 10 s (64 ms of samples) and needs two
  agreeing checks to change. The voltage rises when the load drops (backlight off), so the header
  uses `smoothedBatteryVoltage()` (1-minute average) and skips readings while the backlight is off.
- `batteryPercent()` uses a table measured on this board (runs 12-14, cells 1-3, ~3.9 h with the
  screen on; the board ran until ~2.5 V). Battery Test logs every 10 s to `/battery/run_<n>.csv`
  (cell number in the first line, `# stopped` at the end if STOP was used; up to 10 runs, oldest
  deleted); only runs that ran flat give a curve. `scripts/battery_table.py run_*.csv` turns runs
  into a new table. Without a card reader, a temporary boot-time dump of `/battery` over serial
  works (~70 KB for 10 runs).

## Conventions

- Keep the existing style: `constexpr` constants (pins in `include/pins.h`), camelCase, small helper
  functions, sparse comments that explain why.
- `include/wifi_secrets.h` holds real credentials and is git-ignored; never commit it.
  `include/wifi_secrets.example.h` is the template.
- Temporary test or benchmark code goes in, gets measured over serial, then is removed with
  `git restore` before anything is committed.
