#!/usr/bin/env python3

# Mostly tested like this:
# ./radium.py $GAMES/spike-2/batman-66/batman-0_70_0.spk.squashfs/spk/batman-0_70_0/batman/assets/./lcd/auto_loaded/a59b98f262a742cf6a3717b307252e3c61bba4f3/scene.radium  > ./test-bat-video.json
# ./radium.py $GAMES/spike-2/batman-66/batman-0_70_0.spk.squashfs/spk/batman-0_70_0/batman/assets/./lcd/auto_loaded/b59deafd663e85b406a4d490cd2b2bdf8efcf13a/scene.radium  > ./test-bat-frame.json
# ./radium-player.py ./test-bat-video.json ./test-bat-frame.json

# ./radium.py $GAMES/spike-2/deadpool/deadpool_le-1_14_0.spk.uncompressed-squashfs/spk/deadpool_le-1_14_0/deadpool_le/assets/lcd/demand_loaded/b8aee997b75ecf7719a3081238c8e9cc5b81a704/scene.radium > ./test-dp-overlay.json
# ./radium-player.py ./test-dp-overlay.json

# ./radium.py $GAMES/spike-2/deadpool/deadpool_le-1_14_0.spk.uncompressed-squashfs/spk/deadpool_le-1_14_0/deadpool_le/assets/lcd/demand_loaded/75226d73db5b6dee213a72b35c48e69757473009/91d991e2a33d6286a7a8562a35bdebf96e3495cc/scene.radium > ./test-dp-ninja-multiball.json
# ./radium-player.py ./test-dp-ninja-multiball.json

# ./radium.py $GAMES/spike-2/deadpool/deadpool_le-1_14_0.spk.uncompressed-squashfs/spk/deadpool_le-1_14_0/deadpool_le/assets/lcd/demand_loaded/eca701b5e1d8d195ea35e06f79c2f9355b9ae7a6/500c6bb1e8e00ba459f86d0045b1d8a71234196f/scene.radium > ./test-dp-trex.json
# ./radium-player.py ./test-dp-trex.json

# ./radium.py $GAMES/spike-3/the-walking-dead-remastered/walking_dead_remastered_le-0_79_0.spk-secure/spk/walking_dead_remastered_le-0_79_0/walking_dead_remastered_le/assets/lcd/demand_loaded/0b0ca144152205a1683f4c50ea4093926de55503/scene.radium > ./large-score-text.json
# ./radium.py  $GAMES/spike-3/the-walking-dead-remastered/walking_dead_remastered_le-0_79_0.spk-secure/spk/walking_dead_remastered_le-0_79_0/walking_dead_remastered_le/assets/lcd/./auto_loaded/156037dda18be3ec1f226ef985a9e6c434ed04f2/scene.radium > ./large-file.json

# Very incomplete

# Radium support
# - Not respecting 'FrameRate' correctly (probably?)

# Spine support
# - Weighted meshes are handled separately from rest
# - Barely any features supported, and no complete checks if unsupported features are used
# - No standard API to set slot attachments for example

import os
import time
import sys
import json
import colorsys

import pyglet
from pyglet.gl import *
from OpenGL.GL import *
from OpenGL.GLU import *
from pyglet.graphics.shader import Shader, ShaderProgram
import numpy as np



# Hack for pointer search
#sys.setrecursionlimit(1000000)

# Hack to get stdout
sys.stdout.reconfigure(line_buffering=True)


def dp(*args):
    if False:
        print(*args)
def softAssert(check):
    if not check:
        pass #print("Some soft-assert failed!")

def debug_palette(n):
    # HSV: evenly spaced hues, full saturation, full value
    hues = np.linspace(0, 1, n, endpoint=False)
    hsv = np.stack([hues, np.ones(n) * 0.5, np.ones(n)], axis=1)  # (n,3)
    rgb = np.array([colorsys.hsv_to_rgb(*h) for h in hsv])
    return rgb

if len(sys.argv) < 2:
    print("Usage: python <radium.json> [...]")
    sys.exit(1)


WIDTH, HEIGHT = 1360, 768
from pyglet.gl import Config
config = Config(double_buffer=True, major_version=2, minor_version=1)
window = pyglet.window.Window(WIDTH, HEIGHT, "SKE Radium Player", config=config, vsync=True)

# Wait for the window to settle
if True:
    time.sleep(1.0)

glEnable(GL_TEXTURE_2D)
time_ = 0


# mix needs to output `tmp` which is RGBA of the sprite; the framework will add the color
def createProgram(mix):
    vertex = """#version 130
    varying vec4 col;
    varying vec4 uv;
    void main() {
        uv = gl_MultiTexCoord0;
        col = gl_Color;
        gl_Position = ftransform();
    }"""
    fragment = """#version 130
    varying vec4 col;
    varying vec4 uv;
    uniform sampler2D tex;
    uniform vec4 colAdd;
    uniform vec4 colMul;
    void main() {
        vec4 sample = texture2D(tex, uv.xy);
        %s
        gl_FragColor = clamp(tmp + colAdd * tmp.a, 0.0, 1.0);
    }
    """ % mix


    vert_shader = Shader(vertex, 'vertex')
    frag_shader = Shader(fragment, 'fragment')
    program = ShaderProgram(vert_shader, frag_shader)
    program['tex'] = 0
    return program

# Roughly based on Radium::ShaderLibrary
program_font = createProgram("""
    vec4 font = vec4(col.rgb, 1.0) * sample.r; // Assume full alpha in font color
    vec4 tmp = clamp(colMul * font, 0.0, 1.0);
""")
program_customFont = createProgram("""
    vec4 font = sample;
    vec4 tmp = clamp(colMul * font, 0.0, 1.0);
""")
program_texture = createProgram("""
    vec4 tmp = colMul * sample;
""")


def loadTex(width, height, format, data):
    radiumFormatToGl = {
        4: GL_COMPRESSED_RGBA_S3TC_DXT1_EXT,
        5: GL_COMPRESSED_RGBA_S3TC_DXT5_EXT,
        # 6: GL_COMPRESSED_RGBA_S3TC_DXT5_EXT
    }

    format_gl = radiumFormatToGl[format]

    tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex_id)

    # Ensure data is bytes
    if not isinstance(data, (bytes, bytearray)):
        data = bytes(data)
        print("fixup!")

    glCompressedTexImage2D(
        GL_TEXTURE_2D,
        0,
        format_gl,
        width,
        height,
        0,
        #len(data),
        data  # pass a pointer to the data
    )

    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)

    return tex_id

# Nothing to do here?
def load_untyped(untyped):
    return untyped

class Spine():


    @staticmethod
    def getAnimationDuration(animation):
        duration = 1e-6
        bones = animation.get('bones', [])
        for boneName in bones:
            bone = bones[boneName]
            for key in bone:
                duration = max(duration, bone[key][-1]['time'])

        return duration




    def __init__(self, jsonData, atlasData, textures):
        self.jsonData = jsonData
        self.textures = textures

        # Direct mapping from texture name to texture data + atlas index (= everything for rendering)
        #FIXME: Directly output UVs
        self.textureDescriptors = {}

        atlases = {}
        lines = atlasData.decode('utf-8').split("\n")
        def readLine():
            nonlocal lines
            line = lines[0]
            lines = lines[1:]

            print("read '%s'" % line)

            # Just some sanity check on spine file format
            assert(line == line.rstrip())

            return line
        assert(readLine() == "")

        # Assume that this adds an atlas
        #FIXME: Have not seen a file with multiple atlases yet
        while len(lines) > 0:
            atlasName = readLine()
            atlas = { 'textures': {} }
            atlases[atlasName] = atlas

            def readString(s):
                return s
            def readVec2(s):
                parts = s.split(",")
                return [int(part) for part in parts]
            def readBool(s):
                values = {
                    'false': False,
                    'true': True
                }
                return values[s]
            def readInt(s):
                return int(s)

            while len(lines) > 0:
                line = readLine()
                if line == "":
                    break
                key, colon, value = line.partition(":")
                if colon == ':':
                    readers = {
                        'size': readVec2,
                        'format': readString,
                        'filter': readString,
                        'repeat': readString,
                    }
                    key = key.strip()
                    value = value.strip()
                    atlas[key] = readers[key](value)
                else:
                    textureName = key
                    line = ""
                    texture = {}
                    # Read original texture data
                    while len(lines) > 0:
                        # Peek to see if this texture continues
                        if(lines[0][0:2] != "  "):
                            break
                        line = readLine()
                        line = line[2:]
                        key, colon, value = line.partition(":")
                        assert(colon == ":")
                        readers = {
                            'rotate': readBool,
                            'xy': readVec2,
                            'size': readVec2,
                            'orig': readVec2,
                            'offset': readVec2,
                            'index': readInt,
                        }
                        key = key.strip()
                        value = value.strip()
                        texture[key] = readers[key](value)
                        #FIXME: Have not seen a file with multiple textures yet
                    atlas['textures'][textureName] = texture

                    # Check for unimplemented features
                    assert(texture['rotate'] == False)
                    assert(texture['offset'] == [0, 0])
                    assert(texture['index'] == -1)

                    #FIXME: Do this in a separate step
                    assert(not textureName in self.textureDescriptors)
                    self.textureDescriptors[textureName] = {
                        **texture,
                        'atlasIndex': len(atlases) - 1
                    }
        assert(len(lines) == 0)

        self.atlases = atlases
        assert(len(self.atlases) == len(textures))

        # Configure texture clamping and filtering
        for i, atlasName in enumerate(self.atlases):
            atlas = self.atlases[atlasName]

            filters = {
                'Linear': GL_LINEAR,
                'Nearest': GL_NEAREST
            }

            glBindTexture(GL_TEXTURE_2D, self.textures[i])

            minFilter, magFilter = atlas['filter'].split(",")
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filters[minFilter])
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filters[magFilter])

            assert(atlas['repeat'] == 'none')
            #glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            #glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)


            pass

        # FIXME: Put all of these in the same list
        weightedMeshes = {}
        untyped = []

        #FIXME: This is bad, should mostly be done in the render loop
        skins = jsonData['skins']
        for skinName in skins:
            skinObj = skins[skinName]
            for slotName in skinObj:
                slotObj = skinObj[slotName]
                for attachmentName in slotObj:
                    attachmentObj = slotObj[attachmentName]
                    
                    if 'type' in attachmentObj:
                        type = attachmentObj['type']
                        if type == "weightedmesh":
                            skinWeightedMeshes = weightedMeshes.get(skinName, {})
                            skinSlotWeightedMeshes = skinWeightedMeshes.get(slotName, {})
                            skinSlotWeightedMeshes[attachmentName] = load_weightedmesh(attachmentObj)
                            skinWeightedMeshes[slotName] = skinSlotWeightedMeshes
                            weightedMeshes[skinName] = skinWeightedMeshes
                            

        # Helper to lookup bone names to bone indices
        self.boneIndices = {}
        for i, bone in enumerate(jsonData['bones']):
            self.boneIndices[bone['name']] = i

        self.skeleton = initSkeleton(jsonData['bones'])

        #boneTransforms[0]

        self.untyped = untyped
        self.weightedMeshes = weightedMeshes

        animations = jsonData['animations']
        animationNames = list(animations.keys())

        wantedAnimationName = ["DinoJump", "Run"]
        animationName = animationNames[0 % len(animationNames)]
        for c in wantedAnimationName:
            if c in animationNames:
                animationName = c
                break
        print("Playing animation '%s'" % animationName)
        self.animation = animations[animationName]
        self.animationDuration = Spine.getAnimationDuration(self.animation)
        print("Duration: %.3f seconds" % self.animationDuration)

        self.startTime = time.time()
       

    def render(self, rootTransform, animationTime):
        # Hack to only render specific loops
        if False:
            allowed = [
                "XqSSwm8aTuC1zZqqxo9M9nXqA1w", # trex
                "fYwHTGUZPHCHz46BzyJygPNefYM" # deadpool
            ]
            hash = self.jsonData['skeleton']['hash']
            if not hash in allowed:
                print("Skipping '%s'!" % hash)
                return
            s = 1
            dx = WIDTH/2
            dy = HEIGHT/2
            #rootTransform = identity4x4() @ translate4x4(vec3(dx, dy, 0)) @ scale4x4(vec3(s,s,1))

        animationState = getAnimationState(animationTime, self.animation)
        boneTransforms = animationStateToBoneTransforms(self.skeleton, animationState['bones'])
        
        #FIXME: This should be done for all root bones!?
        boneTransforms[0] = boneTransforms[0] @ (rootTransform @ scale4x4(vec3(1, -1, 1)))

        # Combine all bone transformations
        boneStates = applyBoneTransforms(self.skeleton, boneTransforms)


        def drawWeightedMeshWithDebug(weightedMesh, textureName, wireframe, atlas, td):
            if wireframe:
                glLineWidth(1.0)
                glBindTexture(GL_TEXTURE_2D, 0) 
                glPolygonMode(GL_FRONT_AND_BACK, GL_LINE)

                #FIXME: hash name of slot or something for the debug color
                debugCount = 10
                debugIndex = 0
                palette = debug_palette(debugCount)
                glColor4f(*palette[debugIndex][0:3], 1.0)

            mesh = applySkinningToWeightedMesh(weightedMesh, boneStates)

            # Fixup UVs
            #FIXME: Use a texture matrix instead?!
            #       Same hacks exist in RadiumScene
            for vertex in mesh['vertices']:
                # This should use the texture for the mesh instead
                assert(td['orig'] == td['size'])
                assert(td['xy'] == [0,0])
                assert(td['offset'] == [0,0])
                o = vec2(*td['xy']) / vec2(*atlas['size']) # FIXME: This scale comes from the texture atlas info; texture is 2048x2048, but data is 1577x1577
                f = vec2(*td['size']) / vec2(*atlas['size']) # FIXME: This scale comes from the texture atlas info; texture is 2048x2048, but data is 1577x1577
                vertex['uv'] = o + vertex['uv'] * f

            drawMesh(mesh)
            if wireframe:
                glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)

        def _prepareTexture(textureName):
            td = self.textureDescriptors[textureName]
            atlasIndex = td['atlasIndex']
            atlas = list(self.atlases.values())[atlasIndex]
            
            glBindTexture(GL_TEXTURE_2D, self.textures[atlasIndex])
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

            return atlas, td

        def drawUntypedSkin(skin, attachmentName, boneMatrix, atlas, td):
            for key in skin:
                assert(key in ['x', 'y', 'width', 'height'])

            applyContext({
                'transform': boneMatrix
            }, None)
            
            x = skin.get('x', 0)
            y = skin.get('y', 0) #FIXME: Not sure if this exists?
            w = skin['width']
            h = skin['height']

            vxy = vec2(*td['xy'])
            vsize = vec2(*td['size'])
            vatlasSize = vec2(*atlas['size'])
            #uvlt = (vxy+vec2(vsize[0], 0)) / vatlasSize
            #uvrb = (vxy+vec2(0, vsize[1])) / vatlasSize
            uvlt = vxy / vatlasSize
            uvrb = (vxy+vsize) / vatlasSize

            dx = -w/2
            dy = -h/2
            drawQuad(*uvlt, *uvrb, x + dx, y + h + dy, x + w + dx, y + dy)


        # Accessor for skins
        skins = self.jsonData['skins']

        # Draw each slot
        slots = self.jsonData['slots']

        def getSortKey(index_slotObj):
            index, slotObj = index_slotObj
            offset = animationState['drawOrder'].get(slotObj['name'], 0)
            # The sorting is apparently not stable; if element at index 3 has offset -3 it should draw before index 0
            # Not sure what happens if element at index 4 also has offset -4; which should get drawn first?
            if offset < 0:
                offset -= 1 / (2 + index)
            return index + offset

        # Sort by draw order
        sortedSlots = sorted(enumerate(slots), key=getSortKey)
        sortedSlots = [value for _, value in sortedSlots]

        # Draw
        for slotObj in sortedSlots:

            slotName = slotObj['name']
            boneName = slotObj['bone']
            boneIndex = self.boneIndices[boneName] #FIXME: Fixup slots object so it points at indices directly
            
            #FIXME: Where's this from? Just controlled by API?
            skinName = "default"

            # Check if the animation wants to override the attachment
            attachmentName = animationState['slots'].get(slotName, slotObj)['attachment']
            #print(attachmentName)
            
            # Used to hide objects
            if attachmentName == None:
                continue

            slotSkin = skins.get(skinName, skins['default'])[slotName]
            attachmentSkin = slotSkin[attachmentName]

            textureName = attachmentSkin.get('path', attachmentName)
            

            if 'type' in attachmentSkin:
                type = attachmentSkin['type']
                if type == "weightedmesh":

                    atlas, td = _prepareTexture(textureName)

                    weightedMesh = self.weightedMeshes.get(skinName, self.weightedMeshes['default'])[slotName][attachmentName]
                    if False:
                        glColor4f(0.5, 0.5, 0.5, 1.0)
                        drawWeightedMeshWithDebug(weightedMesh, textureName, False, atlas, td)
                        drawWeightedMeshWithDebug(weightedMesh, textureName, True, atlas, td)
                    else:
                        glColor4f(1.0, 1.0, 1.0, 1.0)
                        drawWeightedMeshWithDebug(weightedMesh, textureName, False, atlas, td)

                    if False:
                        glBindTexture(GL_TEXTURE_2D, 0)
                        drawBones(self.skeleton, boneStates)


                elif type == 'boundingbox':
                    softAssert(False) #FIXME: !!!!!
                else:
                    print("Unknown skin type: %s" % type)
                    assert(False)
            else:
                atlas, td = _prepareTexture(textureName)

                drawUntypedSkin(attachmentSkin, attachmentName, boneStates[boneIndex], atlas, td)
                


def load_weightedmesh(data):
    
    uvs = data['uvs']
    triangles = data['triangles']
    vertices = data['vertices']

    assert(len(triangles) % 3 == 0)
    
    i = 0
    v = []
    c = 0
    while i < len(vertices):
        def r():
            nonlocal i
            v = vertices[i]
            i += 1
            return v
        x = r()
        
        wSum = 0
        bones = []

        # FIXME: keep arrays non-interleaved to avoid duplication of UVs
        s, t = uvs[c*2:c*2+2]
        for j in range(x):
    
            a = r() # bone index?
            x = r() # position on bone?
            y = r() 
            w = r() # weight of bone?

            bones += [{'boneIndex': a, 'position': vec3(x, y, 1), 'uv': vec2(s, t), 'boneWeight': w}]
            #print("  ", ("%+10.5f\t" * 4) % (a,x,y,w))
            wSum += w
        assert(abs(wSum - 1.0) < 1e-3)
        v += [{ 'bones': bones }]
        c += 1
        

    hull = data['hull'] # Just some number?

    return {
        'vertices': v,
        'indices': data['triangles']
    }

def applySkinningToWeightedMesh(weightedMesh, boneStates):
    vertices = []
    for i, vertex in enumerate(weightedMesh['vertices']):
        position = vec3(0,0,0)
        for boneVertex in vertex['bones']:
            boneMatrix = boneStates[boneVertex['boneIndex']]            
            position += ((boneMatrix @ vec4(*boneVertex['position'], 1)) * boneVertex['boneWeight'])[0:3]
        vertices += [{ 'position': position, 'uv': boneVertex['uv'] }]
    return {
        'vertices': vertices,
        'indices': weightedMesh['indices']
    }

def drawBones(skeleton, boneStates):
    glLineWidth(5.0)
    for i, bone in enumerate(skeleton):
    
        if not bone['name'] in ['Spine', 'LeftShoulder', 'RightShoulder']:
            pass #continue

        boneMatrix = boneStates[i]
        start = boneMatrix @ vec3(0,0,1)
        end = boneMatrix @ vec3(-bone['length'],0,1)


        glBindTexture(GL_TEXTURE_2D, 0)
        glBegin(GL_LINES)

        glColor4f(1,0,0,1)
        glVertex3f(start[0], start[1], 1)
        glColor4f(0,1,0,1)
        glVertex3f(end[0], end[1], 1)

        glEnd()


        # Bone center
        xy = (start + end) * 0.5
        

        #FIXME: Skip if dir is too short?
        dir = end - start
        angle = np.rad2deg(np.arctan2(dir[1], dir[0]))

        drawDebugText(bone['name'], ('Arial', 14), angle, xy[0:2], 'center', 'center')
        

            


    glColor4f(1,1,1,1)

# We create one label and keep re-using it; otherwise we'll get random errors
# Probably because pyglet would create a new object each frame and some background shader compilation goes wrong?
label = pyglet.text.Label("")
def drawDebugText(text, font, rotation, xy, anchor_x, anchor_y):
    if False:
        return
    l = label
    font_name, font_size = font
    x, y = xy

    # Reuse the existing label
    label.text = text
    label.font_name = font_name
    label.font_size = font_size
    label.rotation = rotation
    label.anchor_x = anchor_x
    label.anchor_y = anchor_y

    w = 3
    c = 8
    l.color = (0,0,0,0xFF)
    for i in range(c):
        alpha = i / c * np.pi * 2
        l.x = np.sin(alpha) * w + x
        l.y = np.cos(alpha) * w + window.height - y
        l.draw()
    l.color = (0xFF,0xFF,0xFF,0xFF)
    l.x = x
    l.y = window.height - y
    l.draw()

def drawMesh(mesh):
    glBegin(GL_TRIANGLES)
    for index in mesh['indices']:
        vertex = mesh['vertices'][index]
        uv = vertex['uv']
        position = vertex['position']
        glTexCoord2f(uv[0], uv[1]); glVertex3f(position[0], position[1], position[2])
    glEnd()


def drawQuad(ul, ut, ur, ub, left, top, right, bottom, rotateUv=False):
    glBegin(GL_QUADS)
    l, t, r, b = (left, top, right, bottom)

    uvTL = (ul, ut)
    uvTR = (ur, ut)
    uvBR = (ur, ub)
    uvBL = (ul, ub)
    if rotateUv:
        uvTL, uvTR, uvBR, uvBL = uvTR, uvBR, uvBL, uvTL

    glTexCoord2f(*uvTL); glVertex3f(l, t, 1)
    glTexCoord2f(*uvTR); glVertex3f(r, t, 1)
    glTexCoord2f(*uvBR); glVertex3f(r, b, 1)
    glTexCoord2f(*uvBL); glVertex3f(l, b, 1)
    glEnd()

def vec2(x, y):
    return np.array([x, y], dtype=float)
def vec3(x, y, z):
    return np.array([x, y, z], dtype=float)
def vec4(x, y, z, w):
    return np.array([x, y, z, w], dtype=float)

def loadMat4(m):
    return np.array(m, dtype=float)


def identity4x4():
    return np.array([
        [1, 0, 0, 0],
        [0, 1, 0, 0],
        [0, 0, 1, 0],
        [0, 0, 0, 1]
    ], dtype=float)
def translate4x4(xyz):
    x, y, z = xyz
    return np.array([
        [1, 0, 0, x],
        [0, 1, 0, y],
        [0, 0, 1, z],
        [0, 0, 0, 1]
    ], dtype=float)
def scale4x4(xyz):
    x, y, z = xyz
    return np.array([
        [x, 0, 0, 0],
        [0, y, 0, 0],
        [0, 0, z, 0],
        [0, 0, 0, 1]
    ], dtype=float)

def rotateZ4x4(deg):
    rad = np.deg2rad(deg)
    c, s = np.cos(rad), np.sin(rad)
    return np.array([
        [c, -s, 0, 0],
        [s,  c, 0, 0],
        [0,  0, 1, 0],
        [0,  0, 0, 1],
    ], dtype=float)


def findBoneIndex(skeleton, name):
    for i, parentCandidate in enumerate(skeleton):
        if parentCandidate['name'] == name:
            return i
    return None

def initSkeleton(bones):
    boneStates = []
    for bone in bones:
            
        if 'parent' in bone:
            parent = findBoneIndex(boneStates, bone['parent'])
            assert(parent != None)
        else:
            parent = None

        # Check for unsupported features
        for key in bone:
            assert(key in ['name', 'parent', 'x', 'y', 'rotation', 'scaleX', 'scaleY', 'length'])

        # Calculate the local transform in which objects get placed
        transform = identity4x4()
        transform = transform @ translate4x4(vec3(bone.get('x', 0), bone.get('y', 0), 0))
        transform = transform @ rotateZ4x4(bone.get('rotation', 0))
        transform = transform @ scale4x4(vec3(bone.get('scaleX', 1), bone.get('scaleY', 1), 1))

        boneStates += [{'name': bone['name'], 'parent': parent, 'length': bone.get('length', 0), 'transform': transform }]
    return boneStates

def applyBoneTransforms(skeleton, boneTransforms):
    boneStates = []
    for i, bone in enumerate(skeleton):
        state = bone['transform']
        parent = bone['parent']
        state = boneTransforms[i] @ state
        if parent != None:
            state = boneStates[parent] @ state
        boneStates += [state]
    return boneStates


def findStartFrame(time, keyframes, timeField='time'):
    #FIXME: Should do a binary search instead
    #FIXME: bisect.bisect(a, x, lo=0, hi=len(a), *, key=None)
    for i, keyframe in enumerate(keyframes):
        if time < keyframe[timeField]:
            return i - 1
    return len(keyframes) - 1

def findSurroundingFrames(time, keyframes, timeField='time'):
    frame = findStartFrame(time, keyframes, timeField)
    
    a = keyframes[max(0, frame+0)]
    b = keyframes[min(frame+1, len(keyframes)-1)]

    if a != b:
        assert(a[timeField] <= time)
        assert(time <= b[timeField])

    # FIXME: unlerp?
    t = time - a[timeField] # Get time relative to A
    l = b[timeField] - a[timeField] # Get time between frames
    t = 0.5 if l < 1e-6 else t / l # Get relative time between frames

    return a, b, t

def lerp(a, b, t):
    return a * (1.0 - t) + b * t

def curved(curve, a, b, t):
    if curve == None:
        return lerp(a, b, t)
    if curve == 'stepped':
        return a
    
    # Vibe coded Newton-Raphson bezier curve evaluator
    def bezier(T, x1, y1, x2, y2, iters=8):
        def X(t):  return 3*(1-t)**2*t*x1 + 3*(1-t)*t**2*x2 + t**3
        def dX(t): return 6*(1-t)*t*(x2 - x1) + 3*(1-t)**2*x1 + 3*t**2*(1 - x2)
        def Y(t):  return 3*(1-t)**2*t*y1 + 3*(1-t)*t**2*y2 + t**3
        t = T
        for _ in range(iters):
            t -= (X(t) - T) / (dX(t) + 1e-12)
            t = np.clip(t, 0.0, 1.0)

        return Y(t)

    assert(len(curve) == 4)
    t = bezier(t, *curve)
    #FIXME: Test / verify correctness
    return lerp(a, b, t)
    
def interpolateTranslate(time, keyframes):
    a, b, t = findSurroundingFrames(time, keyframes)
    curve = b.get('curve', None)
    return curved(curve, vec2(a['x'],a['y']), vec2(b['x'],b['y']), t)
def interpolateRotate(time, keyframes):
    a, b, t = findSurroundingFrames(time, keyframes)
    curve = b.get('curve', None)
    return curved(curve, a['angle'], b['angle'], t)
def interpolateAttachment(time, keyframes):
    a, b, t = findSurroundingFrames(time, keyframes)
    # Expect only a time and name field
    assert(len(a) == 2)
    return a['name']



def getAnimationState(time, animation):
    state = {}


    if True:
        bones = animation.get('bones', [])

        interpolator = {
            'rotate': interpolateRotate,
            'scale': interpolateTranslate, #FIXME: Rename?
            'translate': interpolateTranslate
        }

        boneStates = {}
        for boneName in bones:
            bone = bones[boneName]
            boneState = {}
            for key in bone:
                boneState[key] = interpolator[key](time, bone[key])
            boneStates[boneName] = boneState

        state['bones'] = boneStates


    #FIXME: Same structure as bones - just different interpolators; refactor?
    if True:
        slots = animation.get('slots', [])

        interpolator = {
            'attachment': interpolateAttachment
        }

        slotStates = {}
        for slotName in slots:
            slot = slots[slotName]
            slotState = {}
            for key in slot:
                slotState[key] = interpolator[key](time, slot[key])
            slotStates[slotName] = slotState

        state['slots'] = slotStates

    
    if True:
        drawOrders = animation.get('drawOrder', [])
        if len(drawOrders) == 0:
            result = {}
        else:
            a, b, t = findSurroundingFrames(time, drawOrders)

            # Convert to dict
            result = {item["slot"]: item['offset'] for item in a['offsets']}

        state['drawOrder'] = result

    return state


def animationStateToBoneTransforms(skeleton, animationState):
    boneTransforms = []
    for bone in skeleton:
        matrix = identity4x4()
        if bone['name'] in animationState:
            boneAnimationState = animationState[bone['name']]
            matrix = matrix @ rotateZ4x4(boneAnimationState.get('rotate', 0))
            matrix = matrix @ translate4x4(vec3(*boneAnimationState.get('translate', vec2(0,0)), 0))
            matrix = matrix @ scale4x4(vec3(*boneAnimationState.get('scale', vec2(1,1)), 1))
        boneTransforms += [matrix]
    return boneTransforms


#getBone("Neck1") # Gets the transformation of the tip



def applyContext(ctx, program):

    #ctx['transform'].ctypes.data_as(POINTER(GLfloat))
    matrix = (GLfloat * 16)(
        *ctx['transform'][0],
        *ctx['transform'][1],
        *ctx['transform'][2],
        *ctx['transform'][3],
    )

    glLoadTransposeMatrixf(matrix)
    
    if program == None:
        glUseProgram(0)
    else:
        glUseProgram(program.id)
        program['colAdd'] = ctx['color']['Addition']
        program['colMul'] = ctx['color']['Multiplication']

class RadiumScene():

    class _Playable():
        def _initPlayable(self):
            self._playbackSpeed = 1.0 # FIXME: !!!

        def _findFrame(self, index):
            assert(False)

        def play(self, startFrameIncl, endFrameIncl, loop):
            self._frame = 0
            self._loop = loop
            self._startFrame = self._findFrame(startFrameIncl)
            self._frameCount = self._findFrame(endFrameIncl) - self._startFrame + 1
        
        def _updatePlayable(self, ctx):
            self._frame += self._playbackSpeed * ctx['speedFactor']
        
        def _getFrame(self, factor=1.0):
            relFrame = self._frame * factor
            if self._loop:
                relFrame = relFrame % self._frameCount
            else:
                relFrame = min(relFrame, self._frameCount - 1)
            return self._startFrame + relFrame

    class Character():
        def __init__(self, scene, data):
            self.scene = scene
            self.data = data
            self.visible = True

        # To be overriden
        def _update(self, ctx):
            pass

        # To be overriden
        def _render(self, ctx):
            assert(False)

        def setVisible(self, visible):
            self.visible = visible

        def render(self, ctx):
            self._update(ctx)
            if self.visible:
                self._render(ctx)

    class Sprite(Character, _Playable):

        def _getSpriteData(self):
            return self.data

        def __init__(self, scene, data):
            super().__init__(scene, data)

            data = self._getSpriteData()

            #self.name = data['Character']['Name']

            #FIXME: Convert elements to object
            self._elements = data['Elements']

            # Stuff for Playable
            self._initPlayable()
            self.play(1, data['FrameCount'], True)

            return

        def __len__(self):
            return len(self._elements)

        def _elementToObject(self, element, frame=1):
            element, _ = self.scene.undoPtrStuff(element)
            characterPtr = self.interpolateCharacter(frame, element['Character']['Keyframes'])
            character, type = self.scene.undoPtrStuff(characterPtr)
            return self._characterToObject(character, type)

        def __getitem__(self, index):
            if isinstance(index, str):
                # Get element by name
                for element in self._elements:
                    obj = self._elementToObject(element)
                    element, _ = self.scene.undoPtrStuff(element)
                    if index == element['Name']:
                        return self._elementToObject(element)
                assert(False)
            if isinstance(index, int):
                # Get element by index
                return self._elementToObject(self._elements[index])
            if isinstance(index, tuple):
                # Try to find the index at a specific frame
                if Frame == None:
                    #FIXME: Try to find the first matching index?
                    assert(False)
                else:
                    #FIXME: (index, frame)
                    assert(False)
            assert(False)

        @staticmethod
        def interpolateVisible(frame, keyframes):
            assert(keyframes[0]['Frame'] == 1)
            a, b, t = findSurroundingFrames(frame, keyframes, 'Frame')
            #FIXME: When does interpolation happen? at A? at B? inbetween?
            return a['Value']

        @staticmethod
        def interpolateColorTransform(frame, keyframes):
            default = {
                    'Multiplication': vec4(1,1,1,1),
                    'Addition': vec4(0,0,0,0)
            }
            if len(keyframes) == 0 or keyframes[0]['Frame'] != 1:
                keyframes = [{
                    'Frame': 1,
                    'Value': default
                }] + keyframes

            a, b, t = findSurroundingFrames(frame, keyframes, 'Frame')

            # Looks like there's no interpolation here?
            if False:
                r = {}
                for key in default:
                    assert(key in a['Value'])
                    assert(key in b['Value'])
                    r[key] = lerp(vec4(*a['Value'][key]), vec4(*b['Value'][key]), t)
                return r

            return a['Value']

        @staticmethod
        def interpolateTransform(frame, keyframes): 
            a, b, t = findSurroundingFrames(frame, keyframes, 'Frame')
            #FIXME: Split into components and actually interpolate nicely?
            return lerp(loadMat4(a['Value']['Matrix4x4']).T, loadMat4(b['Value']['Matrix4x4']).T, t)

        @staticmethod
        def interpolateCharacter(frame, keyframes):
            a, b, t = findSurroundingFrames(frame, keyframes, 'Frame')
            return a['Value']

        def _findFrame(self, frame):
            data = self._getSpriteData()
            if isinstance(frame, int):
                if frame < 0:
                    return data['FrameCount'] + frame
                return frame
            if isinstance(frame, tuple):
                assert(len(frame) == 2)
                return self._findFrame(frame[0]) + frame[1]
            if isinstance(frame, str):
                return data['FrameLabels'][frame]
            assert(False)

        def _update(self, ctx):
            self._updatePlayable(ctx)

        #FIXME: loadCharacter ?
        def _characterToObject(self, character, type):
            id = character['_id']
            if id in self.scene.objs:
                return self.scene.objs[id]

            print("Creating character", id)

            classes = {
                'Sprite': self.scene.Sprite,
                'Shape': self.scene.Shape,
                'Bitmap': self.scene.Bitmap,
                "Text": self.scene.Text,
                'Video': self.scene.Video,
                'Spine': self.scene.Spine,
                'StreamingFlipbook': self.scene.StreamingFlipbook
            }

            if not type in classes:
                print(type, id)
                assert(False)

            obj = classes[type](self.scene, character)
            self.scene.objs[id] = obj
            return obj

        def _render(self, ctx):
            sprite = self._getSpriteData()
            
            frame = np.floor(self._getFrame())

            for element in sprite['Elements']:
                element, _ = self.scene.undoPtrStuff(element)

                #FIXME: !!!
                depth = element['Depth']

                visible = self.interpolateVisible(frame, element['Visible']['Keyframes'])
                #FIXME: Do invisible sprites still render children?
                if not visible:
                    continue
                colorTransform = self.interpolateColorTransform(frame, element['ColorTransform']['Keyframes'])
                transform = self.interpolateTransform(frame, element['Transform']['Keyframes'])
                characterPtr = self.interpolateCharacter(frame, element['Character']['Keyframes'])

                childCtx = {
                    'speedFactor': ctx['speedFactor'],
                    'transform': ctx['transform'] @ transform,
                    'color': {
                        'Multiplication': np.clip(ctx['color']['Multiplication'] * colorTransform['Multiplication'], 0.0, 1.0),
                        'Addition': np.clip(ctx['color']['Addition'] + colorTransform['Addition'], 0.0, 1.0)
                    }
                }

                # Move in Z axis
                childCtx['transform'][2][3] = -depth
            
                character, type = self.scene.undoPtrStuff(characterPtr)
                obj = self._characterToObject(character, type)
                obj.render(childCtx)
                

        


    def __init__(self, path):

        # Hack to make refactors easier when moving functions to other classes
        self.scene = self

        self.data = json.loads(open(path, 'rb').read().decode())

        # Collect all objects by pointer and init null pointer
        self.ptrs = { 0: None }
        def collectPtrs(obj):
            if isinstance(obj, dict):

                if "ptr_wrapper" in obj:
                    ptr_wrapper = obj['ptr_wrapper']
                    if 'data' in ptr_wrapper:
                        id = ptr_wrapper['id']

                        # Hack to preserve the pointer location
                        self.ptrs[id] = { '_id': id, **ptr_wrapper['data'] }

                for k, v in obj.items():
                    collectPtrs(v)
            elif isinstance(obj, list):
                for v in obj:
                    collectPtrs(v)

        collectPtrs(self.data)
        print("Collected all pointers")


        self.images = {}
        self.videos = {}
        self.spines = {}


        self.sprite = self.Sprite(self.scene, self.data['Sprite'])

        # Cache for pointers which got converted to objects
        self.objs = {}



    def undoPtrStuff(self, x):
        assert(isinstance(x, dict))
        def getType(x):
            if '_polymorphic_type_old' in x:
                return x['_polymorphic_type_old']
            if '_polymorphic_type_new' in x:
                return x['_polymorphic_type_new']
            if '_polymorphic_type_unk' in x:
                return x['_polymorphic_type_unk']
            return None
        type = getType(x)
        if 'ptr_wrapper' in x:
            id = x['ptr_wrapper']['id']
            return self.ptrs[id], type
        return x, type


    @staticmethod
    def createTextureFromImage(image):
        print("Creating texture from image")
        buffer = image['Buffer']
        assert(buffer['FileName'] == "")
        data = open(buffer['Buffer']['_ref'], 'rb').read()
        tex = loadTex(image['Dimensions']['Width'], image['Dimensions']['Height'], image['Format'], data)
        return tex

    def loadImage(self, image):

        # nullptr
        if image == None:
            return 0

        id = image['_id']
        if id in self.images:
            return self.images[id]
        print("Loading image", id)

        tex = self.createTextureFromImage(image)

        self.images[id] = tex
        return tex

    def createTextureFromStreamingImageFrame(self, streamingImageFrame):
        print("Creating texture from streaming image frame")
        buffer, _ = self.scene.undoPtrStuff(streamingImageFrame['Buffer'])
        assert(buffer['Buffer'] == None)
        imagePath = self.scene.assetPath(buffer['FileName'])
        data = open(imagePath, 'rb').read()
        tex = loadTex(streamingImageFrame['Dimensions']['Width'], streamingImageFrame['Dimensions']['Height'], streamingImageFrame['Format'], data)
        return tex

    def loadStreamingImageFrame(self, streamingImageFrame):
        #FIXME: Maybe not store this in self.images?
        id = streamingImageFrame['_id']
        if id in self.images:
            return self.images[id]
        print("Loading streaming image frame", id)

        tex = self.createTextureFromStreamingImageFrame(streamingImageFrame)

        self.images[id] = tex
        return tex

    class Shape(Character):
        def _render(self, ctx):
            shape = self.data

            bitmap, type = self.scene.undoPtrStuff(shape['Bitmap'])
            assert(type == 'Bitmap')

            image, _ = self.scene.undoPtrStuff(bitmap['Image'])

            applyContext(ctx, program_texture)
            glBindTexture(GL_TEXTURE_2D, self.scene.loadImage(image)) 
            glEnable(GL_BLEND)
            
            
            # Crop to bitmap size
            i = vec2(image['Dimensions']['Width'], image['Dimensions']['Height'])
            b = vec2(bitmap['Dimensions']['Width'], bitmap['Dimensions']['Height'])
            s, t = b / i

            drawQuad(0, 0, s, t, shape['Rectangle']['Left'], shape['Rectangle']['Top'], shape['Rectangle']['Right'], shape['Rectangle']['Bottom'])
        

    class Bitmap(Character):
        def _render(self, ctx):
            bitmap = self.data

            image, _ = self.scene.undoPtrStuff(bitmap['Image'])

            applyContext(ctx, program_texture)
            glBindTexture(GL_TEXTURE_2D, self.scene.loadImage(image)) 
            glEnable(GL_BLEND)
            
            # Crop to bitmap size
            i = vec2(image['Dimensions']['Width'], image['Dimensions']['Height'])
            b = vec2(bitmap['Dimensions']['Width'], bitmap['Dimensions']['Height'])
            s, t = b / i

            drawQuad(0, 0, s, t, 0, 0, bitmap['Dimensions']['Width'], bitmap['Dimensions']['Height'])

    class Text(Character, _Playable):
        
        def __init__(self, scene, data):
            super().__init__(scene, data)

            self._initPlayable()
            self._playbackSpeed = 1.0

            text = self.data

            animatedFonts = text['AnimatedFonts']

            self.play(0, len(animatedFonts) - 1, True)

        def _findFrame(self, index):
            return index

        def _update(self, ctx):
            self._updatePlayable(ctx)

        def _render(self, ctx):
            text = self.data

            bounds = text["Bounds"] # Left, Top, Right, Bottom
            color = vec4(*text["Color"])
            multiline = text["Multiline"]
            wordwrap = text["WordWrap"]
            alignment = text["Alignment"]
            linespacing = text["LineSpacing"]
            letterspacing = text["LetterSpacing"]
            scaleToBounds = text.get("ScaleToBounds", False) # Added later
            verticalAlignment = text.get("VerticalAlignment", None) # Added later

            softAssert(scaleToBounds == False)

            font, _ = self.scene.undoPtrStuff(text['Font'])

            animatedFonts = text['AnimatedFonts']
            if len(animatedFonts) == 0:
                useFont = font
            else:
                frame = int(np.floor(self._getFrame()))
                animatedFont, _ = self.scene.undoPtrStuff(text['AnimatedFonts'][frame])
                useFont = animatedFont

            #FIXME: To lazy to refactor code
            font = useFont

            lineheight = font["LineHeight"]


            
            #"Ascent": 28.0,
            #"Descent": 6.0,

            dp(alignment)
            softAssert(alignment == 1)
            dp(verticalAlignment)
            softAssert(verticalAlignment == 0)

            # Custom fonts always seem to be in `CustomInstances` of the font, instead of `Instances`
            # 
            softAssert(font['Custom'] == False) # What does this mean?

            x = bounds['Left']
            y = bounds['Top']

            glyphs = font['Glyphs']

            def symbolKey(symbol):
                symbolIndex = ord(symbol)
                # JSON needs keys as string
                return str(symbolIndex)

            # We don't want to hijack rendering of special characters we use
            assert(symbolKey('\n') not in glyphs)

            boundsWidth = bounds['Right'] - bounds['Left']
            boundsHeight = bounds['Bottom'] - bounds['Top']

            # Draw bounds
            if False:
                glUseProgram(0)
                glColor4f(1,0,1,1)
                glBindTexture(GL_TEXTURE_2D, 0)
                drawQuad(0,0,0,0, bounds['Left'], bounds['Top'], bounds['Right'], bounds['Bottom'])
                glUseProgram(program_font.id)

            glColor4f(*color)

            def advance(glyph):
                return glyph['XCellIncrement'] + letterspacing


            def layoutText(layout):
                x = 0
                row = None
                rows = []

                wordStart = None

                i = 0
                def startRow():
                    nonlocal row
                    row = {
                        'glyphs': []
                    }
                def finishRow():
                    nonlocal x
                    nonlocal row
                    nonlocal rows
                    width = x
                    if len(row['glyphs']) > 0:
                        width -= letterspacing
                    row['width'] = width
                    rows += [row]
                    x = 0
                    startRow()

        

                startRow()
                content = text['Text']
                while i < len(content):
                    symbol = content[i]

                    if symbol == '\n':
                        assert(multiline == True) # How else would this work?
                        finishRow()
                        i += 1
                        continue

                    # If this letter would be outside of the space, then go back one row
                    #FIXME: This probably breaks if the word is longer than the space
                    if wordwrap:
                        assert(scaleToBounds == False)
                        if x > boundsWidth:
                            assert(multiline == True) # How else would this work
                            undoChars = i - wordStart
                            for glyph in row['glyphs'][-undoChars:]:
                                x -= advance(glyph)
                            row['glyphs'] = row['glyphs'][0:-undoChars]
                            i -= undoChars
                            dp("Wordwrap!")
                            finishRow()
                            continue

                    # Remember where the current word started
                    if symbol == ' ':
                        wordStart = None
                    elif wordStart == None:
                        wordStart = i
                        dp("Last wordstart here: ...%s|%s..." % (content[wordStart-3:wordStart], content[wordStart:wordStart+15]))

                    key = symbolKey(symbol)
                    glyph, _ = self.scene.undoPtrStuff(glyphs[key])
                    #print(glyph)

                    softAssert(glyph["Padding"] == 0)
                    
                    w = glyph["Width"]
                    h = glyph["Height"]

                    row['glyphs'] += [glyph]
                    x += advance(glyph)
                    
                    assert(glyph['YCellIncrement'] == 0)

                    i += 1
                
                # Force flushing the current line
                finishRow()

                return {
                    'rows': rows
                }


            layoutInfo = layoutText(None)
            rows = layoutInfo['rows']

            textHeight = len(rows) * lineheight + (len(rows) - 1) * linespacing
            space = boundsHeight - textHeight

            y = bounds['Top'] + space / 2

            # Prepare blend mode
            #glBlendFunc(GL_SRC_COLOR, GL_ONE_MINUS_SRC_COLOR)
            program = program_customFont if font['Custom'] else program_font
        
            applyContext(ctx, program)
            glEnable(GL_BLEND)

            for row in rows:

                space = boundsWidth - row['width']
                x = bounds['Left'] + space / 2

                for glyph in row['glyphs']:

                    w = glyph["Width"]
                    h = glyph["Height"]

                    tc = glyph["TextureCoordinates"]
                    uvl = tc['Left']
                    uvt = tc['Top']
                    uvr = tc['Right']
                    uvb = tc['Bottom']                  
            
                    glyphImage = glyph["Image"]
                    glyphImage, _ = self.scene.undoPtrStuff(glyphImage)

                    glBindTexture(GL_TEXTURE_2D, self.scene.loadImage(glyphImage))

                    dx = 0 # -glyph["XOrigin"]
                    dy = -font['Descent'] - h + lineheight
                    drawQuad(uvl, uvt, uvr, uvb, x + dx, y + dy, x + dx + w, y + dy + h, glyph["TextureRotated"])

                    x += advance(glyph)

                y += lineheight + linespacing

            # Set default blend mode again
            glUseProgram(0)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            glColor4f(1,1,1,1)



            linkedFont, _ = self.scene.undoPtrStuff(text['LinkedFont'])
            softAssert(len(linkedFont) == 0)



    def loadSpine(self, spine):
        id = spine['Character']['Id']
        if id in self.spines:
            return self.spines[id]
        print("Loading spine", id)

        jsonData = json.loads(open(spine['JsonData']['_ref'], 'rb').read().decode('utf-8'))
        atlasData = open(spine['AtlasData']['_ref'], 'rb').read()
        texs = []
        for image in spine['Images']:
            image, _ = self.scene.undoPtrStuff(image)
            texs += [self.createTextureFromImage(image)]

        player = Spine(jsonData, atlasData, texs)

        self.spines[id] = player
        return player

    def assetPath(self, fileName):
        return self.data["_path"].rpartition("/")[0] + "/scene.assets/" + fileName

    # Not a "Playable" because the video player provides the timeline
    class Video(Character):

        def __init__(self, scene, data):
            super().__init__(scene, data)

            self._player = None

        def setClip(self, videoName):
            video = self.data
                                            
            videos = video["Buffer"]
            buffer, _ = self.scene.undoPtrStuff(videos[videoName])
            assert(buffer['Buffer'] == None)
            videoPath = self.scene.assetPath(buffer['FileName'])
            
            if self._player != None:
                self._player.delete()

            player = pyglet.media.Player()
            media = pyglet.media.load(videoPath)
            player.queue(media)
            player.play()

            self._player = player

        def _render(self, ctx):
            video = self.data

            #FIXME: video["AudioStream"]
            applyContext(ctx, program_texture)
            def getTex():
                p = self._player
                if p == None:
                    return 0
                elif p.texture == None:
                    return 0
                else:
                    return p.texture.id
            glBindTexture(GL_TEXTURE_2D, getTex()) 
            glEnable(GL_BLEND)
            drawQuad(0, 0, 1, 1, 0, 0, video['Dimensions']['Width'], video['Dimensions']['Height'])

    class Spine(Character, _Playable):

        def __init__(self, scene, data):
            super().__init__(scene, data)

            self._renderer = self.scene.loadSpine(data)

            spine = self.data

            animations = self._renderer.jsonData['animations']
            animationNames = list(animations.keys())

            self.setAnimation(animationNames[0])
            self.play(0, None, True)

            self._initPlayable()
            self._playbackSpeed = 1.0

        def _findFrame(self, index):
            if index == None:
                return Spine.getAnimationDuration(self._renderer.animation) * 60
            return index

        def setAnimation(self, animationName):
            spine = self.data

            animations = self._renderer.jsonData['animations']
            self._renderer.animation = animations[animationName]

        def _update(self, ctx):
            self._updatePlayable(ctx)

        def _render(self, ctx):
            self._renderer.render(ctx['transform'], self._getFrame() / 60)


    class StreamingFlipbook(Sprite):

        def _getSpriteData(self):
            return self.data['Sprite']

        def __init__(self, scene, data):
            super().__init__(scene, data)

            sprite = data['Sprite']
            self._sprite = self.scene.Sprite(self.scene, sprite)

        def _render(self, ctx):
            streamingFlipbook = self.data

            frameCount = self._sprite.data['FrameCount']

            frame = round(self._frame / 2)

            imageFrames = streamingFlipbook["Images"]["Frames"]
            assert(len(imageFrames) == frameCount)
            imageFrame, _ = self.scene.undoPtrStuff(imageFrames[np.clip(frame - 1, 0, frameCount - 1)])

            #FIXME: Which size to use for rendering?
            assert(imageFrame['Dimensions'] == streamingFlipbook['Dimensions'])

            #FIXME: How to use imageFrame["ImageAssetId"] ?
            imageFrameCtx = {
                **ctx,
                'transform': ctx['transform'] @ loadMat4(imageFrame["Matrix"]).T
            }
            applyContext(imageFrameCtx, program_texture)
            glBindTexture(GL_TEXTURE_2D, self.scene.loadStreamingImageFrame(imageFrame)) 
            glEnable(GL_BLEND)
            
            # Crop to bitmap size
            i = vec2(imageFrame['Dimensions']['Width'], imageFrame['Dimensions']['Height'])
            b = vec2(streamingFlipbook['Dimensions']['Width'], streamingFlipbook['Dimensions']['Height'])
            s, t = b / i

            drawQuad(0, 0, s, t, 0, 0, streamingFlipbook['Dimensions']['Width'], streamingFlipbook['Dimensions']['Height'])

            #FIXME: Does it process child elements?
            #FIXME: Does it draw in the current frames matrix maybe?

            self._sprite.render(ctx) #FIXME: Specify frame?


    def render(self, rootMatrix):
        ctx = {
            'speedFactor': self.data['FrameRate'] / 30.0,
            'transform': rootMatrix, #identity4x4(),
            'color': {
                'Multiplication': vec4(1,1,1,1),
                'Addition': vec4(0,0,0,0),
            }
        }
        self.sprite.render(ctx)


radiumScenes = []
for path in sys.argv[1:]:
    radiumScene = RadiumScene(path)


    # Code to drive animations
    if True:
        sc = radiumScene
        s = sc.sprite
        p = os.path.abspath(sc.data['_path'])

        # Deadpool LE 1.14 T-Rex chase sequence
        # Compare https://youtu.be/a-WnKqja-pk?t=580
        if p.endswith("/deadpool_le/assets/lcd/demand_loaded/eca701b5e1d8d195ea35e06f79c2f9355b9ae7a6/500c6bb1e8e00ba459f86d0045b1d8a71234196f/scene.radium"):

            # Somehow the background doesn't loop cleanly?
            softAssert(False)


            s.play("TRexQuestLoop", "TRexQuestLoop", True)

            # The default animation for this shows some shrapnel, so we hide it entirely
            # Game code accesses through 'TRexLoop_Instance.DeadPoolMain_Instance.DeadpoolCharacter_Instance.GrenadeSpine_Instance'
            s['TRexLoop_Instance']['DeadPoolMain_Instance']['DeadpoolCharacter_Instance']['GrenadeSpine_Instance'].setVisible(False)
            s['TRexLoop_Instance']['DeadPoolMain_Instance']['DeadpoolCharacter_Instance']['DeadpoolSpine_Instance'].setAnimation("Run")
            s['TRexLoop_Instance']['DeadPoolMain_Instance']['DeadpoolCharacter_Instance']['DeadpoolSpine_Instance'].play(0, None, True)

            #FIXME: Hide 'QuestLoopText'
            
            # Alternatively:
            #s.play("TRexQuestExtraction", "TRexQuestExtraction", True)

        # The Walking Dead Remastered LE 0.79.0 scene where you can kill zombies
        if p.endswith('/walking_dead_remastered_le/assets/lcd/./auto_loaded/156037dda18be3ec1f226ef985a9e6c434ed04f2/scene.radium'):
            pass #FIXME: !!!

        # Deadpool LE 1.14 fourth-wall-break
        if p.endswith('/deadpool_le/assets/lcd/demand_loaded/b8aee997b75ecf7719a3081238c8e9cc5b81a704/scene.radium'):

            # Because this is a spine animation, we don't actually know how long it is
            s['Deadpool_Instance'].setAnimation('DP_VO_DP_EB_ARE_YOU_SHOOTING_THAT_EXTRA_BALL_OR_WHAT_2')
            s['Deadpool_Instance'].play(0, None, False)

        # King Kong Pro 0.88 main screen frame
        if p.endswith('/king_kong_pro/assets/lcd/auto_loaded/9d57875196c613785a1eee010c55223a0f1aa821/scene.radium'):
            pass #FIXME: !!!

        # King Kong Pro 0.88 main screen score
        if p.endswith('/king_kong_pro/assets/lcd/auto_loaded/6cd5668f1f8189d6aa5e79203f12a0d0a4c90038/scene.radium'):

            #print(s.data['FrameLabels'])
            s.play('active_score_only', 'active_score_only', True)


            # The main score font animation has:
            """
            "FrameFunctions": {
                "1": {
                "Functions": [
                    {
                    "Name": "SetAnimation",
                    "Arguments": [
                        "Straight",
                        "20",
                        "25",
                        "0"
                    ]
                    }
                ]
                }
            }
            """


        def dumpChildren(s, frame=0, level=0):
            for element in s._elements:
                    obj = s._elementToObject(element)
                    element, _ = s.scene.undoPtrStuff(element)
                    print("%sElement '%s' (Frame %d / %d) %s" % ('    ' * level, element['Name'], frame, s.data['FrameCount'], s.data['FrameLabels']))

                    for kf in element['Character']['Keyframes']:
                        frame = kf['Frame']                       
                        character, type = s.scene.undoPtrStuff(kf['Value'])
                        obj = s._characterToObject(character, type)

                        if isinstance(obj, RadiumScene.Sprite):
                            dumpChildren(obj, frame, level+1)
        dumpChildren(s)
        dumpChildren(s)

        # King Kong Pro 0.88 intro
        # Compare https://youtu.be/OCp5Ria5IIA?t=626
        # Compare https://youtu.be/Esw-G7rUTw8?t=18
        if p.endswith('/king_kong_pro/assets/lcd/auto_loaded/3270fd1d90cc40c096572f033620096bee4e3370/scene.radium'):

            # Start playback of the main animation
            s.play("open_start", "open_end", False)

            # Animate the curtain opening (this is the default state)
            s['ImageSeq_CurtainsOpening_Instance'].play(0, -1, False)

            # Avoid scene selection
            s['IslandSceneSelectText_Instance'].setVisible(False)

            # Fill the screen
            s['VideoSurface'].setClip('Kong_Intro_Pod1') # Seems to pick one of Pod1 to Pod9

            # Apply the overlay for the main intro
            s['GameIntroTitleAnim_Instance'].setVisible(False) #play("intro_start", "intro_end", True)

            # Somehow the game activates both curtains, regardless of frame-range, so disable this one
            s['ImageSeq_CurtainsClosing_Instance'].setVisible(False)

            # Show that year overlay (this is the default state)
            s['GameIntroDateText_Instance'].play(0, -1, False)

            #FIXME: When the Kong_Intro_Pod* has finished playing the "King Kong\nMyth of Terror Island"
            #s['GameIntroTitleAnim_Instance'].setVisible(True) #play("intro_start", "intro_end", True)

            #FIXME: Then some other stuff


            #FIXME: Then the curtains close
            #s['ImageSeq_CurtainsClosing_Instance'].setVisible(True)


    radiumScenes += [radiumScene]
animationDuration = 1e5

#FIXME: Use this for premul alpha?
def setBlend():
    glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
    glBlendFuncSeparate(GL_ONE, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);

@window.event
def on_draw():
    window.clear()
    glEnable(GL_DEPTH_TEST)
    glClearColor(0.5, 0.5, 0.5, 1.0)
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

    # Default blend mode
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()


    # Hacks for controlling the viewport
    pad = 0
    dx = 0 #-WIDTH / 2
    dy = 0 # -HEIGHT / 2

    # Construct a good viewport
    l = -pad + dx
    r = WIDTH + pad + dx
    t = -pad + dy
    b = HEIGHT + pad + dy
    # Left, Right, Bottom, Top, Near, Far
    glOrtho(l, r, b, t, 0, 100)


    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()


    # Radium rendering
    glDisable(GL_CULL_FACE)



    for radiumScene in radiumScenes:
        
        m = identity4x4()

        # The ninja multiball scene in deadpool appears to be rendered in its FrameSize and only then gets upscaled.
        # I have not checked on a real game if this is the case.
        # Here's why I think that:
        # - The rope the ninjas slide down is a bitmap in the first half, some images are aligned to 0.5 pixels
        # - When the rope is straight, it's represented by a bitmap of width = 1
        if True:
            fs = radiumScene.data['FrameSize']
            w = fs['Right'] - fs['Left']
            h = fs['Bottom'] - fs['Top']
            m = m @ scale4x4(vec3(window.width / w, window.height / h, 1))
            m = translate4x4(vec3(-0.5, 0, 0)) @ m # Move upscaled scene by half-pixel to avoid some stupid artifacts
        radiumScene.render(m)
    
        # A bit of a hack to return to a clean state
        glLoadIdentity()
        

    
    lineHeight = 25
    if False:
        drawDebugText("Animation: '%s'" % animationName, ('Arial', 14), 0, vec2(10, 10 + lineHeight * 0), 'left', 'top')
    drawDebugText("Time: %.2f / %.2f [s]" % (0.0, animationDuration), ('Arial', 14), 0, vec2(10, 10 + lineHeight * 1), 'left', 'top')


def update(dt):
    global time_
    time_ += 1.0 / 60.0 #FIXME: Use dt?



pyglet.clock.schedule_interval(update, 1/60.0)
pyglet.app.run()
