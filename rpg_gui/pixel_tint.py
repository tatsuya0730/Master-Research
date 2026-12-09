"""Small RGBA tint for native Tk PNGs, preserving every alpha byte."""
import struct
import zlib
import tkinter as tk


def photo_rgba(photo):
    png = photo.tk.call(str(photo), 'data', '-format', 'png')
    offset, payload = 8, bytearray()
    while offset < len(png):
        size = struct.unpack('>I', png[offset:offset+4])[0]
        kind = png[offset+4:offset+8]
        data = png[offset+8:offset+8+size]
        if kind == b'IHDR':
            width, height, depth, color, _, _, interlace = struct.unpack('>IIBBBBB', data)
            if (depth, color, interlace) != (8, 6, 0):
                raise ValueError('Expected native Tk 8-bit noninterlaced RGBA PNG')
        elif kind == b'IDAT':
            payload.extend(data)
        offset += size+12
    packed = zlib.decompress(payload)
    stride, previous, rows = width*4, bytearray(width*4), bytearray()
    for y in range(height):
        start = y*(stride+1)
        method = packed[start]
        row = bytearray(packed[start+1:start+1+stride])
        for i in range(stride):
            a = row[i-4] if i >= 4 else 0
            b = previous[i]
            c = previous[i-4] if i >= 4 else 0
            if method == 1:
                predictor = a
            elif method == 2:
                predictor = b
            elif method == 3:
                predictor = (a+b)//2
            elif method == 4:
                p = a+b-c
                distances = (abs(p-a), abs(p-b), abs(p-c))
                predictor = (a, b, c)[distances.index(min(distances))]
            elif method == 0:
                predictor = 0
            else:
                raise ValueError('Unknown PNG row filter')
            row[i] = (row[i]+predictor) & 255
        rows.extend(row)
        previous = row
    return width, height, rows


def charge_tint(photo):
    width, height, rgba = photo_rgba(photo)
    for i in range(0, len(rgba), 4):
        rgba[i] = min(255, rgba[i]+24)
        rgba[i+1] = min(255, int(rgba[i+1]*.88)+8)
        rgba[i+2] = int(rgba[i+2]*.78)
    return rgba_photo(photo, width, height, rgba)


def grayscale_photo(photo):
    width, height, rgba = photo_rgba(photo)
    for i in range(0, len(rgba), 4):
        value = round(.2126*rgba[i] + .7152*rgba[i+1] + .0722*rgba[i+2])
        rgba[i:i+3] = bytes((value, value, value))
    return rgba_photo(photo, width, height, rgba)


def rgba_photo(photo, width, height, rgba):
    """Encode RGB changes without discarding translucent edge pixels."""
    def chunk(kind, data):
        return struct.pack('>I', len(data))+kind+data+struct.pack('>I', zlib.crc32(kind+data)&0xffffffff)
    rows = b''.join(b'\0'+rgba[y*width*4:(y+1)*width*4] for y in range(height))
    png = b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))
    png += chunk(b'IDAT', zlib.compress(rows))+chunk(b'IEND', b'')
    return tk.PhotoImage(master=photo.tk, data=png, format='png')
