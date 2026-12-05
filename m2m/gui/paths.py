import os

SETTINGS_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'settings'))
PRESETS_DIR = os.path.join(SETTINGS_DIR, 'tracker_presets')
SNAPSHOTS_DIR = os.path.join(SETTINGS_DIR, 'snapshots')
SNAPSHOT_SUFFIX = '.snapshot.json'


def preset_names():
    os.makedirs(PRESETS_DIR, exist_ok=True)
    return sorted(os.path.splitext(f)[0] for f in os.listdir(PRESETS_DIR)
                  if f.endswith('.json') and not f.endswith(SNAPSHOT_SUFFIX))


def preset_path(name):
    return os.path.join(PRESETS_DIR, name + '.json')


def snapshot_names():
    os.makedirs(SNAPSHOTS_DIR, exist_ok=True)
    return sorted(f[:-len(SNAPSHOT_SUFFIX)] for f in os.listdir(SNAPSHOTS_DIR) if f.endswith(SNAPSHOT_SUFFIX))


def snapshot_path(name):
    return os.path.join(SNAPSHOTS_DIR, name + SNAPSHOT_SUFFIX)
