"""F12 專用全新合成來源的隔離位置檢查。"""
import os
from pathlib import Path
import re

SOURCE_NAME = 'synthetic_main_42f484b9f27b47328b7d268a866cc755'


def validate_f12_build_root(value: str, *, must_exist: bool) -> Path:
    root = Path(value)
    if os.name != 'nt' or not root.is_absolute():
        raise ValueError('F12 fixture root 只接受 Windows 絕對路徑')
    if (root.name != SOURCE_NAME or not re.fullmatch(r'f12_fixture_[0-9a-f]{32}', root.parent.name)
            or os.path.normcase(str(root.parent.parent)) != os.path.normcase(r'C:\t')):
        raise ValueError('F12 fixture root 不在具名 C:/t 隔離範圍')
    for part in (root, *root.parents):
        if part.exists():
            if part.is_symlink() or getattr(part.lstat(), 'st_file_attributes', 0) & 0x400:
                raise ValueError('F12 fixture root 含 reparse point')
    if os.path.normcase(os.path.abspath(str(root))) != os.path.normcase(str(root.resolve(strict=False))):
        raise ValueError('F12 fixture root 非 canonical 路徑')
    if must_exist and not root.is_dir():
        raise ValueError('F12 fixture root 不存在')
    if not must_exist and root.parent.exists():
        raise ValueError('F12 fixture 任務目錄已存在')
    return root
