from datetime import datetime
from enum import Enum
import mimetypes
import json
from os import path


class MEDIA_CATEGORY(Enum):
    IMAGE = 1
    # OTHERS


def custom_print(message):
    current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"[{current_time}] {message}")


def get_content_type(file_path):
    content_type, _ = mimetypes.guess_type(file_path)
    return content_type or 'application/octet-stream'


def get_file_data(fname, protocol="r", incl_meta=False):
    ext = path.splitext(fname)[1].lower()
    try:
        with open(fname, protocol) as file:
            if ext == ".json":
                data = json.load(file)
            else:
                data = file.read().strip()
    except Exception as e:
        custom_print(f"Error reading file {fname}: {e}")
        return None if not incl_meta else (None, None, None)

    if incl_meta:
        return (data, path.getsize(fname), get_content_type(fname))
    else:
        return data
