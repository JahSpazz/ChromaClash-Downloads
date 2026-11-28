"""Apply the project icon with Win32 and check the resulting release archives."""
import ctypes as C
import hashlib
import shutil
import struct
import zipfile
from pathlib import Path

k = C.WinDLL("kernel32", use_last_error=True)
def api(name, restype, *args):
    fn = getattr(k, name)
    fn.restype, fn.argtypes = restype, args
    return fn

ptr, integer, word = C.c_void_p, C.c_uint32, C.c_uint16
begin = api("BeginUpdateResourceW", ptr, C.c_wchar_p, C.c_int)
update = api("UpdateResourceW", C.c_int, ptr, ptr, ptr, word, ptr, integer)
end = api("EndUpdateResourceW", C.c_int, ptr, C.c_int)
load = api("LoadLibraryExW", ptr, C.c_wchar_p, ptr, integer)
find = api("FindResourceExW", ptr, ptr, ptr, ptr, word)
read = api("LoadResource", ptr, ptr, ptr)
lock = api("LockResource", ptr, ptr)
size = api("SizeofResource", integer, ptr, ptr)
free = api("FreeLibrary", C.c_int, ptr)
def require(result):
    if not result:
        raise C.WinError(C.get_last_error())
    return result

icon = Path("Build/Windows/Application.ico").read_bytes()
count = struct.unpack_from("<H", icon, 4)[0]
group = bytearray(icon[:6])
images = {}
for index in range(count):
    start = 6 + 16 * index
    length, offset = struct.unpack_from("<II", icon, start + 8)
    images[(3, index + 1)] = icon[offset:offset + length]
    group.extend(icon[start:start + 12] + struct.pack("<H", index + 1))

def patch(path, groups):
    data = dict(images)
    for group_id in groups:
        data[(14, group_id)] = bytes(group)
    handle = require(begin(str(path.resolve()), 0))
    try:
        for (kind, rid), payload in data.items():
            require(update(handle, kind, rid, 1033, payload, len(payload)))
    except BaseException:
        end(handle, 1)
        raise
    require(end(handle, 0))
    module = require(load(str(path.resolve()), None, 2))
    try:
        for (kind, rid), expected in data.items():
            resource = require(find(module, kind, rid, 1033))
            actual = C.string_at(require(lock(require(read(module, resource)))), size(module, resource))
            assert actual == expected
    finally:
        free(module)

original = Path("input/ChromaClash-Windows-Playtest.zip")
assert hashlib.file_digest(original.open("rb"), "sha256").hexdigest() == "52b31449d4ba6f1c23c9b72aab554bcd94273522920334bd6cbd7041eae78f40"
targets = {"ChromaClash.exe": (101,123), "ChromaClash/Binaries/Win64/ChromaClash-Win64-Shipping.exe": (123,)}
output = Path("ChromaClash-Windows-Playtest.zip")
with zipfile.ZipFile(original) as src, zipfile.ZipFile(output, "w") as dst:
    for entry in src.infolist():
        if entry.filename in targets:
            exe = Path(entry.filename).name
            path = Path(exe)
            path.write_bytes(src.read(entry))
            patch(path, targets[entry.filename])
            stream = path.open("rb")
        else:
            stream = src.open(entry)
        with stream, dst.open(entry, "w") as writer:
            shutil.copyfileobj(stream, writer, 1024*1024)
with zipfile.ZipFile(original) as src, zipfile.ZipFile(output) as dst:
    assert dst.testzip() is None and src.namelist() == dst.namelist()
    assert {name for name in src.namelist() if src.getinfo(name).CRC != dst.getinfo(name).CRC} == set(targets)
