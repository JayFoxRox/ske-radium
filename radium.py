#!/usr/bin/env python3

# Almost entirely based on star-wars-elg V1.04.0

# tested on:
# - fote 0.86 le
# - king kong pro 0.88.0
# - deadpool le 1.14.0
# - batman '66 0.80.0
# - batman '66 0.70.0
# - batman '66 0.65.0 (see caveat below)
#
# Legacy mode necessary for (and probably before?):
# - batman '66 V0.65 - January 11, 2017
# (No other games before this have been archived before this)
#
# Legacy mode no longer necessary for (and probably afterwards?):
# - batman '66 V0.70.0 - March 22, 2017 ["SPIKE 2 O/S changed to 2.0.4" 0 might be unrelated]
#
# Untested which might require legacy mode:
# - aerosmith-le	2017-03-14	V1.02.0
# (No other games have been archived between legacy and non-legacy files)
#


# Toggle for legacy mode!
isBatman66_0_65_0 = False

import os
import json
import mmap
import struct
import sys
import hashlib

from PIL import Image

nest = 0
def dp(*args):
    if False:
        print("  " * nest, end='')
        print(*args)
def enter():
    global nest
    nest += 1
def exit():
    global nest
    nest -= 1


def crash():
    assert(False)


# Ensure that path is always absolute and no garbage like `/../` or `/./` is contained
# The path will be baked into the output
path = os.path.abspath(sys.argv[1])

file_obj = open(path, mode="rb")
data = mmap.mmap(file_obj.fileno(), length=0, access=mmap.ACCESS_READ)

cursor = 0
def read(l):
    global cursor
    r = data[cursor:cursor+l]
    cursor += l
    return r


def readU8():
    return struct.unpack("<B", read(1))[0]

def readU16():
    return struct.unpack("<H", read(2))[0]

def readU32():
    return struct.unpack("<L", read(4))[0]

def readF32():
    return struct.unpack("<f", read(4))[0]


def readU64():
    return struct.unpack("<Q", read(8))[0]

def readString():
    l = readU64()
    s = read(l)
    assert(s.find(b'\x00') == -1)
    return s

def readVec4():
    return (readF32(), readF32(), readF32(), readF32())

def at():
    dp("at 0x%X" % cursor)

from inspect import signature

def realize(readers):
    o = {}
    for key in readers:
        reader = readers[key]
        s = signature(reader)
        if len(s.parameters) == 0:
            value = reader()
        else:
            value = reader(o)
        o[key] = value
    return o



def skip(target):
    l = target - cursor 
    dp("Skipping 0x%X" % l)
    read(l)



def dumpImage(w, h, xxx, bc):
    if bc == 1: # DXT1
        l = w * h // 2
    elif bc == 2: # DXT3
        l = w * h
    elif bc == 3: # DXT5
        l = w * h
    else:
        assert(False)
    assert(w < 0x10000)
    assert(h < 0x10000)
    dp(len(xxx), l)

    BC_FOURCC = {1:b'DXT1', 2:b'DXT3', 3:b'DXT5'}

    def dds(w,h,bcn,data):
        pf=struct.pack('<II4sIIIII',32,4,BC_FOURCC[bcn],0,0,0,0,0)
        hdr=struct.pack('<IIIIIII11I',124,0x2100F,h,w,len(data),0,1,*([0]*11))
        caps=struct.pack('<IIIII',0x1000,0,0,0,0)
        return b'DDS '+hdr+pf+caps+data

    path = "/tmp/%s_Image_bc%d_%d_%d" % (xxx.name, bc, w, h)

    # Unmodified
    open(path + ".dds", 'wb').write(dds(w, h, bc, xxx))

    # Re-compress
    img = Image.frombytes("RGBA", (w, h), xxx, "bcn", bc)
    img.save(path + ".png")


def readSizeT():
    d = {
        "Width": readU32,
        "Height": readU32
    }
    return realize(d)

class Blob(bytes):
    def __new__(cls, v=b''):
        self = super().__new__(cls, v)
        self.name = "blob_%s" % hashlib.sha256(self).hexdigest()[0:10]
        self.suffix = ".bin"
        return self

def readBinaryFile():
    d = {
        "FileName": readString,
        "Length": readU32,
        "Buffer": lambda x: Blob(read(x['Length'])) if x['FileName'] == b'' else None
    }
    d = realize(d)
    return d

def readBool():
    v = readU8()
    vs = {
        0: False,
        1: True
    }
    return vs[v]


def readBitmap():

    d = {
        "Character": readCharacter,
        "Dimensions": readSizeT,
        "Image": lambda: loadPtrWrapper(b'Image')
    }
    d = realize(d)
    dp(d)
    return d

def readFontGlyph():

    def readKerning():
        c = readSize()
        r = {}
        for i in range(c):
            key = readU16()
            r[key] = readF32()
        return r

    d = {
        "Width": readF32,
        "Height": readF32,
        "XOrigin": readF32,
        "YOrigin": readF32,
        "XCellIncrement": readF32,
        "YCellIncrement": readF32,
        "Padding": readF32,
        "TextureRotated": readBool,
        "TextureCoordinates": readRectangleT,
        "Image": lambda: loadPtrWrapper(b'Image'),
        "Kerning": readKerning,
    }
    d = realize(d)
    dp(d)
    return d    
    
    

def readFontInstance():

    def readMap__u16__FontGlyph():
        l = {}
        c = readSize()
        for j in range(c):
            key = readU16()
            l[key] = loadPtrWrapper(b"FontGlyph")
        return l

    return {
        "FontId": readUint(),
        "LineHeight": readF32(),
        "Ascent": readF32(),
        "Descent": readF32(),
        "Custom": readBool(),
        "Glyphs": readMap__u16__FontGlyph()
    }



def readFont():


    def readMap__int__FontInstance():
        r = {}
        c = readSize()
        for j in range(c):
            key = readInt()
            r[key] = loadPtrWrapper(b"FontInstance")
        return r

    def readVector__u16():
        l = []
        c = readSize()
        for i in range(c):
            v = readU16()
            l += [v]
        return l

    def readMap_int_PtrWrapperFontInstance():
        c = readSize()
        r = {}
        for i in range(c):
            key = readInt()
            value = loadPtrWrapper(b'FontInstance')
            r[key] = value
        return r
    

    def readMap__string__map_int_PtrWrapperFontInstance():
        c = readSize()
        r = {}
        for i in range(c):
            key = readString()
            value = readMap_int_PtrWrapperFontInstance()
            r[key] = value
        return r

    return {
        "Character": readCharacter(),
        "FontName": readString(),
        "Bold": readBool(),
        "Italic": readBool(),
        "Characters": readVector__u16(),
        "Instances": readMap__int__FontInstance(),
        "CustomInstances": readMap__string__map_int_PtrWrapperFontInstance(),
    }    
    
    at()        



def readImage():
    
    d = {
        "Dimensions": readSizeT,
        "Format": readU32,    
        "Buffer": readBinaryFile
    }

    xxx = realize(d)

    bcnFormat = {
        4: 1,
        5: 3,
    }

    if True:
        dumpImage(xxx['Dimensions']['Width'], xxx['Dimensions']['Height'], xxx['Buffer']['Buffer'], bcnFormat[xxx['Format']])

    return xxx



def readRectangleT():
    d = {
        'Left': readF32,
        'Top': readF32,
        'Right': readF32,
        'Bottom': readF32,
    }
    return realize(d)
    
    

def readCharacter():
    d = {
        'Id': readU32,
        'Name': readString
    }
    d = realize(d)
    dp(d)
    return d

def readText():



    d = {
        "Character": readCharacter,
        "Bounds": readRectangleT,
        "Color": readColorT,
        "Multiline": readBool,
        "WordWrap": readBool,
        "Alignment": readU32, # FIXME: Type?
        "LineSpacing": readF32,
        "LetterSpacing": readF32,
        "Text": readString,
    }
    d = realize(d)    

    def readVector__FontInstance():
        r = []
        count = readSize()
        for i in range(count): 
            v = loadPtrWrapper(b'FontInstance')
            r += [v]
        return r

    def readMap__string__FontInstance():
        r = {}
        count = readSize()
        for i in range(count): 
            key = readString()
            r[key] = loadPtrWrapper(b'FontInstance')
        return r

    dx = {          
        "Font": lambda: loadPtrWrapper(b'FontInstance'),
        "LinkedFont": readMap__string__FontInstance,
        "AnimatedFonts": readVector__FontInstance,
    }
    dx = realize(dx)

    if not isBatman66_0_65_0:
        dy = {
            "ScaleToBounds": readBool,
            "VerticalAlignment": readU32
        }
        dy = realize(dy)
    else:
        dy = {}

    d = {**d, **dx, **dy}
    dp(d)

    return d

readSize = readU64
readUint = readU32
readInt = readU32 # FIXME

def readMatrix4x4():
    return [ # Game reads 0x40 bytes binary with a tag(?) "Matrix4x4"
        readVec4(),
        readVec4(),
        readVec4(),
        readVec4(),
    ]

def readSoundEvent():
    d = {
        "SyncStop": readBool,
        "SyncNoMultiple": readBool,
        "Sound": loadSharedPtr(b'Sound')
    }
    return realize(d)

def dumpSound(binaryFile, sampleRate, sampleSize, channels, compression):
    path = "/tmp/%s_Sound_%d_%s_%d_%d" % (xxx.name, sampleRate, sampleSize, channels, compression)

    # Unmodified
    open(path + ".bin", 'wb').write(xxx)


def readSound():
    d = {
        "Character": readCharacter,
        "SampleRate": readUint,
        "SampleSize": readUint,
        "Channels": readUint,
        "Compression": readInt,
        "Buffer": readBinaryFile,
    }
    d = realize(d)
    if True:
        dumpSound(d['Buffer'], d['SampleRate'], d['SampleSize'], d['Channels'], d['Compression'])
    return d

def readElement():
    d = {
        "Name": readString,
        "Depth": readUint,
    }
    d = realize(d)
    
    def readList(reader):
        count = readSize()
        r = []
        for i in range(count):
            d = {
                'Frame': readUint,    
                "Value": reader
            }
            r += [realize(d)]
        return r

    def readArguments():
        count = readSize()
        arguments = []
        for i in range(count):
            arguments += [readString()]
        return arguments

    def readFunctions():     
        count = readSize()
        r = []
        for i in range(count):   
            r += [{
                'Name': readString(),
                'Arguments': readArguments()
            }]
        return r

    def readFunctionBag():
        return {
            'Functions': readFunctions()
        }
    
    def readMap_uint_functionBag():
        count = readSize()
        r = {}
        for i in range(count):
            key = readUint()
            r[key] = readFunctionBag()
        return r
        

    

    dx = {
        "Visible": lambda: { "Keyframes": readList(readBool) },
        "ColorTransform": lambda: { "Keyframes": readList(lambda: {
                    "Multiplication": readColorT(),
                    "Addition": readColorT(),
                })},
        "Transform": lambda: { "Keyframes": readList(lambda: {
                    "Matrix4x4": readMatrix4x4()
                })},
        "Character": lambda: { "Keyframes": readList(lambda:
            loadSharedPtr(b'Character'),
        ) },
        "FrameFunctions": readMap_uint_functionBag
            
    }

    dx = realize(dx)

    d = { **d, **dx }

    dp(d)

    return d

  



def readSprite():

    def readVector_Elements():
        count = readSize()
        r = []
        for i in range(count):
            at()
            r += [loadPtrWrapper(b'Element')]
        return r

    def readVector_SoundEvent():
        count = readSize()
        r = []
        for i in range(count):
            r += [readSoundEvent()]
        return r

    def readMap__uint__vector_SoundEvent():
        count = readSize()
        r = {}
        for i in range(count):
            key = readUint() 
            r[key] = readVector_SoundEvent()
        return r

    def readMap__string__uint():
        count = readSize()
        r = {}
        for i in range(count):
            key = readString()
            r[key] = readUint()
        return r

    d = {
        "Character": readCharacter,
        "FrameCount": readUint,
        "Elements": readVector_Elements,
        "SoundEvents": readMap__uint__vector_SoundEvent,
        "FrameLabels": readMap__string__uint
    }
    d = realize(d)
    dp(d)



    return d


def readVideoClipFrameCallbackData():
    def readUnorderedMap__uint__string():
        c = readSize()
        r = {}
        for i in range(c):
            key = readUint()
            value = readString()
            r[key] = value
        return r

    d = {
        "CallbackFramerate": readInt(),
        "CallbackMap": readUnorderedMap__uint__string()
    }

    return d

def readVideo():

    def readMap__string__VideoClipFrameCallbackData():
        c = readSize()
        r = {}
        for i in range(c):
            key = readString()
            value = loadPtrWrapper(b'VideoClipFrameCallbackData')
            r[key] = value
        return r
    
    def readMap_string_BinaryFile():
        c = readSize()
        r = {}
        for i in range(c):
            key = readString()
            value = loadPtrWrapper(b'BinaryFile')
            r[key] = value
        return r

    d = {
        "Character": readCharacter(),
        "Dimensions": readSizeT(),
        "FrameCount": readInt(),
        "AudioStream": readBool(),
        "Buffer": readMap_string_BinaryFile(),
        "CallbackData": readMap__string__VideoClipFrameCallbackData(),
    }
    return d
        

def readColorT():
    return readVec4()


# This feels hacky, but seems to be correct?
# Types are created once, and if it's used again, it will be retrieved
polyTypes = {}
def loadSharedPtr(unktype):
    poly = readU32()
    index = poly & 0x3FFFFFFF
    if poly & 0x40000000 == 0:
        if poly == 0:
            # Haven't checked what to do, but it probably won't appear?
            print("worst poly 0x%X" % cursor)
            assert(False)
        else:
            if poly & 0x80000000:
                type = readString()
                polyTypes[index] = type
                return {
                    'id': index,
                    'polymorphic_id': poly,
                    '_polymorphic_type_new': type,
                    **loadPtrWrapper(type)
                }
                assert(False)
            else:
                type = polyTypes[index]
                return {
                    'id': index,
                    'polymorphic_id': poly,
                    '_polymorphic_type_old': type,
                    **loadPtrWrapper(type)
                }

    else:
        polyTypes[index] = unktype
        return {
            'id': index,
            'polymorphic_id': poly,
            '_polymorphic_type_unk': unktype,
            **loadPtrWrapper(unktype)
        }

def readComposition():
         
    def readMap__character__ref():
        count = readSize()
        r = {}
        for i in range(count):
            key = readU32()
            r[key] = loadSharedPtr(b'Character')
        return r

    d = {
        "Dictionary": lambda: {
            "Dictionary": readMap__character__ref()
        },
        "FrameSize": lambda: {
            'Left': readInt(),
            'Top': readInt(),
            'Right': readInt(),
            'Bottom': readInt(),
        },
        "FrameRate": readF32,
        "BackgroundColor": readColorT,
        "Sprite": readSprite
    }
    return realize(d)


def readShape():
      return {
        "Character": readCharacter(),
        "Rectangle": readRectangleT(),
        "Bitmap": loadSharedPtr(b"Bitmap")
      }

def readStreamingImageFrame():
    d = {
        "Dimensions": readSizeT(),
        "Format": readUint(),
        "Buffer": loadPtrWrapper(b'BinaryFile'),
        "ImageAssetId": readUint(),
        "Matrix": readMatrix4x4(),
    }
    return d

def readVector(reader):
    c = readSize()
    r = []
    for i in range(c):
        r += [reader()]
    return r

  
def readStreamingFlipbook():
    d = {
        "Sprite": readSprite(),
        "Dimensions": readSizeT(),
        "Images": {
            "Frames": readVector(lambda: loadPtrWrapper(b'StreamingImageFrame'))
        }
    }
    return d

def blobify(data, suffix):
    blob = Blob(data)
    blob.suffix = suffix
    return blob

def readSpine():
    d = {
        "Character": readCharacter(),
        "JsonData": blobify(readString(), "_Spine_JsonData.json"),
        "AtlasData": blobify(readString(), "_Spine_AtlasData.txt"),
        "Images": readVector(lambda: loadPtrWrapper(b'Image'))
    }
    return d

readers = {
    b'Font': readFont,
    b'Bitmap': readBitmap,
    b'Text': readText,
    b'Sprite': readSprite,
    b'Video': readVideo,
    b'RectangleT': readRectangleT,
    b'ColorT': readColorT,
    b'FontInstance': readFontInstance,
    b'FontGlyph': readFontGlyph,
    b'Image': readImage,
    b'Sound': readSound,
    b'Element': readElement,
    b'Character': readCharacter,
    b'Shape': readShape,
    b'BinaryFile': readBinaryFile,
    b'StreamingFlipbook': readStreamingFlipbook,
    b'StreamingImageFrame': readStreamingImageFrame,
    b'VideoClipFrameCallbackData': readVideoClipFrameCallbackData,
    b'Spine': readSpine,
}


def loadPtrWrapper(type):
    ref = readU32()
    obj = {
        "id": ref & 0x3FFFFFFF
    }
    if ref & 0x80000000:
        enter()
        dp("Creating object 0x%08X (one=%s)" % (ref, type))
        x = readers[type]()
        exit()
        obj['data'] = x
        
    return { "ptr_wrapper": obj }


assert(read(1) == b'\x01') # Endianess marker
composition = readComposition()
assert(cursor == len(data))

def toJsonKey(obj):
    if isinstance(obj, bytes):
        return obj.decode('utf-8', errors='replace')
    return obj

def toJsonValue(obj):

    if isinstance(obj, Blob):
        path = "/tmp/%s%s" % (obj.name, obj.suffix)
        open(path, 'wb').write(obj)
        return { "_ref": path }

    if isinstance(obj, dict):
        new_dict = {}
        for k, v in obj.items():
            new_dict[toJsonKey(k)] = toJsonValue(v)
        return new_dict

    if isinstance(obj, list):
        return [toJsonValue(item) for item in obj]

    if isinstance(obj, bytes):
        return obj.decode('utf-8', errors='replace')

    return obj
    
print(json.dumps({ "_path": path, **toJsonValue(composition) }, indent=2))
