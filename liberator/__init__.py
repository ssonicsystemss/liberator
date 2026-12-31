"""LIBERATOR+ by sonicsystems: LIBERATOR's vocal extraction, plus tools for the vocal."""
__version__ = "1.0.0"


def _refresh_path() -> None:
    """Right after install.bat, this process may still carry the PATH from before ffmpeg was installed. Add what is new."""
    import os
    import sys
    if sys.platform != "win32":
        return
    import winreg
    dirs = [r"%LOCALAPPDATA%\Microsoft\WinGet\Links", r"%ProgramFiles%\WinGet\Links"]
    for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                dirs += winreg.QueryValueEx(k, "Path")[0].split(";")
        except OSError:
            pass
    have = os.environ.get("PATH", "").split(";")
    seen = {d.lower().rstrip("\\") for d in have}
    for d in map(os.path.expandvars, dirs):
        if d and d.lower().rstrip("\\") not in seen:
            seen.add(d.lower().rstrip("\\"))
            have.append(d)
    os.environ["PATH"] = ";".join(have)


_refresh_path()
