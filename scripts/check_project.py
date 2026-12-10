#!/usr/bin/env python3
"""Dependency-free source/layout/credential checks. No ROS or hardware required."""

import ast
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
GENERATED = {'.git', '.venv', '__pycache__', 'build', 'install', 'log', '.pytest_cache'}


def main():
    errors = []
    files = [p for p in ROOT.rglob('*') if p.is_file() and not (
        set(p.relative_to(ROOT).parts) & GENERATED)]
    forbidden = [
        ('API credential', re.compile(r'sk-[A-Za-z0-9_-]{12,}')),
        ('private key', re.compile(r'-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----')),
        ('private IPv4 address', re.compile(r'\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b')),
        ('personal Linux workspace', re.compile(r'/home/[A-Za-z0-9_.-]+/(?:dev_ws|dev_wc)\b')),
        ('hardcoded credential', re.compile(
            r'''(?i)(?:password|passwd|api_key)\s*=\s*['"][^'"\n]+['"]''')),
    ]
    trees = {}
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        if path.name == '.env' or path.suffix in ('.pem', '.p12', '.pfx'):
            errors.append(relative + ': credential file must not be published')
        if path.suffix in ('.pt', '.onnx', '.wav', '.zip', '.db3', '.mcap'):
            errors.append(relative + ': downloaded model/media should be excluded')
        try:
            text = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            continue
        for label, pattern in forbidden:
            for line_number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    errors.append(f'{relative}:{line_number}: {label}')
        if path.suffix == '.py':
            try:
                trees[path] = ast.parse(text, filename=relative)
                compile(text, relative, 'exec')
            except SyntaxError as error:
                errors.append(f'{relative}:{error.lineno}: Python syntax error')
        if path.suffix == '.json':
            try:
                json.loads(text)
            except ValueError:
                errors.append(relative + ': invalid JSON')
        if path.suffix == '.md':
            for link in re.findall(r'\[[^\]]*\]\(([^\s)]+)\)', text):
                if '://' not in link and not link.startswith('#'):
                    target = link.split('#', 1)[0]
                    if target and not (path.parent / target).exists():
                        errors.append(relative + ': missing document link ' + target)
    for name in ('ai_pkg', 'my_package', 'my_interfaces'):
        package = ROOT / 'src' / name
        xml = ET.parse(package / 'package.xml').getroot()
        if xml.findtext('name') != name:
            errors.append(name + ': package.xml name mismatch')
        if name != 'my_interfaces':
            tree = trees[package / 'setup.py']
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                    continue
                if node.func.id != 'setup':
                    continue
                arguments = {k.arg: k.value for k in node.keywords}
                entries = ast.literal_eval(arguments['entry_points'])['console_scripts']
                for entry in entries:
                    _, target = entry.split('=', 1)
                    module, function = target.strip().split(':')
                    source = package / (module.replace('.', '/') + '.py')
                    if source not in trees or not any(
                        isinstance(n, ast.FunctionDef) and n.name == function
                        for n in trees.get(source, ast.Module(body=[], type_ignores=[])).body
                    ):
                        errors.append(name + ': invalid executable entry point')
    message = ROOT / 'src/my_interfaces/msg/Command.msg'
    fields = [line.strip() for line in message.read_text(encoding='utf-8').splitlines()
              if line.strip() and not line.lstrip().startswith('#')]
    if fields != ['string cmd']:
        errors.append('Command.msg: expected the unchanged string cmd interface')
    yolo = trees[ROOT / 'src/my_package/my_package/yolo_pedestrian_node.py']
    has_command_topic = any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == 'create_publisher' and len(n.args) >= 2
        and isinstance(n.args[1], ast.Constant) and n.args[1].value == 'pedestrian_command'
        for n in ast.walk(yolo))
    if not has_command_topic:
        errors.append('YOLO node: pedestrian_command publisher missing')
    if errors:
        for error in errors:
            print('FAIL:', error)
        return 1
    print(f'PASS: {len(files)} files; Python/JSON/XML, entry points, document links, '
          'command interface and credential-pattern checks.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
