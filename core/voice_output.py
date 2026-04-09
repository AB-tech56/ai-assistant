import asyncio
import os
import subprocess
import tempfile
import threading
import uuid

import edge_tts


class VoiceOutput:
    def __init__(self, voice="cs-CZ-VlastaNeural"):
        self.voice = voice
        self.lock = threading.RLock()
        self.current_process = None
        self.current_file = None
        self.is_playing = False
        self.playback_id = 0
        self.playback_cancelled = False

    async def _generate_file(self, text: str, output_file: str):
        communicate = edge_tts.Communicate(text=text, voice=self.voice)
        await communicate.save(output_file)

    def speak_async(self, text: str, on_start=None, on_finish=None, on_error=None):
        if not text or not text.strip():
            return

        self.stop()

        with self.lock:
            self.playback_id += 1
            current_id = self.playback_id
            self.playback_cancelled = False

        thread = threading.Thread(
            target=self._worker,
            args=(current_id, text, on_start, on_finish, on_error),
            daemon=True
        )
        thread.start()

    def _worker(self, playback_id: int, text: str, on_start=None, on_finish=None, on_error=None):
        file_path = None
        process = None

        try:
            temp_dir = tempfile.gettempdir()
            filename = f"ai_voice_{uuid.uuid4().hex}.mp3"
            file_path = os.path.join(temp_dir, filename)

            asyncio.run(self._generate_file(text, file_path))

            with self.lock:
                if playback_id != self.playback_id:
                    return

                self.current_file = file_path
                self.is_playing = True
                self.playback_cancelled = False

            escaped_path = file_path.replace("\\", "\\\\").replace("'", "''")

            ps_script = f"""
Add-Type -AssemblyName presentationCore
$player = New-Object System.Windows.Media.MediaPlayer
$script:done = $false
$script:failed = $false

$player.Open([Uri]'{escaped_path}')
$player.add_MediaEnded({{ $script:done = $true }})
$player.add_MediaFailed({{ $script:failed = $true; $script:done = $true }})

$timeout = [DateTime]::Now.AddSeconds(15)
while (-not $player.NaturalDuration.HasTimeSpan -and [DateTime]::Now -lt $timeout) {{
    Start-Sleep -Milliseconds 200
}}

$player.Play()

while (-not $script:done) {{
    Start-Sleep -Milliseconds 200
}}

if ($script:failed) {{
    exit 1
}} else {{
    exit 0
}}
"""

            process = subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-STA",
                    "-Command",
                    ps_script
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )

            with self.lock:
                if playback_id != self.playback_id:
                    try:
                        process.terminate()
                    except Exception:
                        pass
                    return

                self.current_process = process

            if on_start:
                on_start()

            return_code = process.wait()

            with self.lock:
                is_current = playback_id == self.playback_id
                was_cancelled = self.playback_cancelled

            if not is_current:
                return

            if was_cancelled:
                return

            if return_code == 0:
                if on_finish:
                    on_finish()
            else:
                if on_error:
                    on_error("Přehrávání hlasu selhalo.")
                else:
                    print("VOICE ERROR: Playback failed.")

        except Exception as e:
            with self.lock:
                is_current = playback_id == self.playback_id
                was_cancelled = self.playback_cancelled
                if is_current:
                    self.is_playing = False
                    self.current_process = None

            if is_current and not was_cancelled:
                if on_error:
                    on_error(str(e))
                else:
                    print(f"VOICE ERROR: {e}")

        finally:
            with self.lock:
                is_current = playback_id == self.playback_id
                if is_current:
                    self.is_playing = False
                    self.current_process = None
                    self.current_file = None

            if file_path:
                try:
                    if os.path.exists(file_path):
                        os.remove(file_path)
                except Exception:
                    pass

    def stop(self):
        with self.lock:
            process = self.current_process
            self.current_process = None
            self.is_playing = False
            self.playback_cancelled = True

        if process and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=2)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass

    def set_voice(self, voice: str):
        self.voice = voice