#!/usr/bin/env bash
# Run with: bash scripts/build.sh
set -eo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
if [[ ! -f /opt/ros/jazzy/setup.bash ]]; then
  echo 'ROS 2 Jazzy is required. See docs/INSTALL.md.' >&2
  exit 1
fi
if [[ ! -f .venv/bin/activate ]]; then
  echo 'Create .venv and install dependencies first. See docs/INSTALL.md.' >&2
  exit 1
fi
source /opt/ros/jazzy/setup.bash
source .venv/bin/activate
# Invoke colcon with this Python so ROS entry scripts use the project venv.
PYTHONPATH="/usr/lib/python3/dist-packages:${PYTHONPATH:-}" \
python /usr/bin/colcon build --symlink-install \
  --packages-select my_interfaces my_package ai_pkg
echo 'Build complete. Source .venv/bin/activate and install/setup.bash before running.'
