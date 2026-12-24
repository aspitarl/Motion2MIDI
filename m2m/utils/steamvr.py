"""Switch SteamVR between running without a headset (no_hmd) and normal use.

    python -m m2m.utils.steamvr status
    python -m m2m.utils.steamvr no_hmd
    python -m m2m.utils.steamvr normal

SteamVR's "null" driver stands in for the headset, so controllers and trackers work alone. Only the settings in
NO_HMD are changed, in the user's steamvr.vrsettings, which overrides the drivers' own defaults; everything else in
the file is kept. Close SteamVR first: it writes the file itself while it runs. Idea from
https://github.com/username223/SteamVRNoHeadset.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

NO_HMD = {
    'steamvr': {'requireHmd': False, 'forcedDriver': 'null', 'activateMultipleDrivers': True},
    'driver_null': {'enable': True},
}


class SteamVRConfigError(Exception):
    pass


def openvr_paths_file():
    if sys.platform == 'win32':
        return os.path.join(os.environ['LOCALAPPDATA'], 'openvr', 'openvrpaths.vrpath')
    return os.path.expanduser('~/.config/openvr/openvrpaths.vrpath')


def _read_json(path):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except ValueError as e:
        raise SteamVRConfigError(f'{path} is not valid JSON ({e}); nothing was changed')


def settings_path():
    """steamvr.vrsettings, from the path list SteamVR writes when it first runs."""
    paths = openvr_paths_file()
    if not os.path.exists(paths):
        raise SteamVRConfigError(f'{paths} not found. Install SteamVR and start it once.')
    config = _read_json(paths).get('config') or []
    if not config:
        raise SteamVRConfigError(f'no config folder listed in {paths}')
    return os.path.join(config[0], 'steamvr.vrsettings')


def steamvr_running():
    if sys.platform == 'win32':
        out = subprocess.run(['tasklist', '/fi', 'imagename eq vrserver.exe', '/fo', 'csv', '/nh'],
                             capture_output=True, text=True).stdout
        return 'vrserver.exe' in out.lower()
    return subprocess.run(['pgrep', '-x', 'vrserver'], capture_output=True).returncode == 0


def is_no_hmd(settings):
    return all(settings.get(section, {}).get(k) == v for section, keys in NO_HMD.items() for k, v in keys.items())


def with_no_hmd(settings):
    out = dict(settings)
    for section, keys in NO_HMD.items():
        out[section] = {**out.get(section, {}), **keys}
    return out


def without_no_hmd(settings):
    """Remove the no_hmd values, so SteamVR's defaults apply again. A key set to something else is kept."""
    out = dict(settings)
    for section, keys in NO_HMD.items():
        if section in out:
            out[section] = {k: v for k, v in out[section].items() if k not in keys or v != keys[k]}
            if not out[section]:
                del out[section]
    return out


def switch(mode, path):
    """Write the mode to path. Returns False when the file already had it."""
    old = _read_json(path) if os.path.exists(path) else {}
    new = with_no_hmd(old) if mode == 'no_hmd' else without_no_hmd(old)
    if new == old:
        return False
    if os.path.exists(path):
        shutil.copy2(path, path + '.m2m-backup')
    tmp = path + '.m2m-tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(new, f, indent=3)
    os.replace(tmp, path)
    return True


def main(argv=None):
    p = argparse.ArgumentParser(prog='python -m m2m.utils.steamvr', description='SteamVR with or without a headset')
    p.add_argument('mode', choices=['status', 'no_hmd', 'normal'])
    mode = p.parse_args(argv).mode
    try:
        path = settings_path()
        if mode == 'status':
            current = _read_json(path) if os.path.exists(path) else {}
            print(f"mode: {'no_hmd' if is_no_hmd(current) else 'normal'}   ({path})")
            print(f"SteamVR is {'running' if steamvr_running() else 'not running'}")
            return 0
        if steamvr_running():
            raise SteamVRConfigError('SteamVR is running and would overwrite the change. Close it and try again.')
        changed = switch(mode, path)
    except (SteamVRConfigError, OSError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    print(f"{'Switched to' if changed else 'Already'} {mode}. Start SteamVR now.   ({path})")
    return 0


if __name__ == '__main__':
    sys.exit(main())
