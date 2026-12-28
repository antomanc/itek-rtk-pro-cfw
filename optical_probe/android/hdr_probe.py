"""Measure the end-to-end PQ response of a fullscreen mpv session. No DDC writes."""
import argparse
import json
import os
import socket
import subprocess as sp
import tempfile
import time
from pathlib import Path

import numpy as np
import measure as m
from itek_hw import drm, properties, read_eotf

# BT.709 linear primaries expressed in BT.2020 for in-gamut test colors.
MATRIX = np.array([[.627404, .329283, .043313],
                   [.069097, .919540, .011363],
                   [.016391, .088013, .895596]])
LEVELS = [0, .1, .5, 1, 2, 5, 10, 20, 40, 60, 80, 100, 150, 203, 250, 300, 350, 400, 500, 600, 800, 1000]
COLORS = {'R':[1,0,0], 'G':[0,1,0], 'B':[0,0,1], 'C':[0,1,1], 'M':[1,0,1], 'Y':[1,1,0]}
PATCHES = {str(n): np.full(3, n) for n in LEVELS}
PATCHES.update({name: MATRIX @ rgb * 100 for name, rgb in COLORS.items()})


def pq(nits):
    p = (np.array(nits)/10000)**(2610/16384)
    return ((3424/4096 + 2413/128*p) / (1 + 2392/128*p))**(2523/32)


def frame(nits):
    red, green, blue = pq(nits)
    y = .2627*red + .678*green + .0593*blue
    codes = np.rint([64+876*y, 512+896*(blue-y)/1.8814, 512+896*(red-y)/1.4746])
    data = np.empty((3,360,640), dtype='<u2')
    data[:] = np.array([64,512,512])[:,None,None]
    data[:,72:288,128:512] = codes[:,None,None]
    return data


def encode(path):
    options = ('lossless=1:keyint=1:pools=2:log-level=error:repeat-headers=1:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:'
               'master-display=G(8500,39850)B(6550,2300)R(35400,14600)WP(15635,16450)L(10000000,1):max-cll=1000,400')
    sp.run(['ffmpeg','-v','error','-f','rawvideo','-s','640x360','-pix_fmt','yuv444p10le','-r','1','-color_range','tv','-colorspace','bt2020nc','-color_trc','smpte2084','-color_primaries','bt2020','-i','-',
            '-color_range','tv','-colorspace','bt2020nc','-color_trc','smpte2084','-color_primaries','bt2020',
            '-c:v','libx265','-x265-params',options,str(path)],
           input=b''.join(frame(v).tobytes() for v in PATCHES.values()),check=True)


def check():
    s = m.signal()
    fd=os.open('/dev/dri/'+s.path.name.split('-')[0],os.O_RDONLY)
    try:
        drm.drmSetClientCap(fd,3,1)
        conn=properties(fd,int((s.path/'connector_id').read_text()),0xc0c0c0c0)
        crtc=properties(fd,s.crtc,0xcccccccc)
        if read_eotf(fd,conn['HDR_OUTPUT_METADATA']) != 2 or conn.get('Colorspace') != 9 or crtc.get('GAMMA_LUT'):
            raise RuntimeError('Expected HDR10 PQ / BT.2020 RGB without SDR correction')
    finally:
        os.close(fd)


class Player:
    def __init__(self, path, ipc):
        self.proc=sp.Popen(['mpv','--no-config','--no-terminal','--fs','--fs-screen-name='+m.signal().path.name.split('-',1)[1],
            '--pause','--keep-open','--no-osc','--osd-level=0','--no-audio','--vo=gpu-next','--gpu-api=vulkan',
            '--gpu-context=waylandvk','--target-colorspace-hint=yes','--target-colorspace-hint-mode=source',
            '--hdr-compute-peak=no','--target-peak=1000','--input-ipc-server='+str(ipc),str(path)])
        self.sock=socket.socket(socket.AF_UNIX)
        self.sock.settimeout(4)
        try:
            for _ in range(60):
                if ipc.exists(): break
                time.sleep(.05)
            self.sock.connect(str(ipc))
            self.pipe=self.sock.makefile('rb')
            time.sleep(2)
        except BaseException:
            self.close()
            raise

    def close(self):
        self.sock.close()
        self.proc.terminate()
        self.proc.wait(timeout=5)

    def call(self,*args):
        self.sock.sendall(json.dumps({'command':args}).encode()+b'\n')
        while True:
            line=self.pipe.readline()
            if not line: raise RuntimeError("mpv closed")
            reply=json.loads(line)
            if 'error' in reply:
                if reply['error']!='success': raise RuntimeError(reply)
                return reply.get('data')

    def show(self,name):
        index=list(PATCHES).index(name)
        self.call('seek',index,'absolute+exact')
        for _ in range(35):
            time.sleep(.05)
            if not self.call('get_property','seeking') and abs(self.call('get_property','time-pos')-index)<.05:
                break
        else: raise RuntimeError('mpv seek timeout')
        time.sleep(.45)
        if not self.call('get_property','pause'): raise RuntimeError('Playback unpaused')
        check()


def capture(player,names,exp):
    if not exp:
        player.show('1000')
        time.sleep(9)
        exp=16666667
        for _ in range(20):
            _,_,_,rgb,clip=m.shot(exp)
            print('Exposure',exp,rgb,clip,flush=True)
            if clip < 10 and .28<max(rgb)<.72 and rgb[1]==max(rgb): break
            exp=int(min(100000000,max(200000,exp*(.5 if clip>=10 else .52/max(.001,max(rgb))))))
        else: raise ValueError('Exposure failed')
    fixed=None
    prev=0
    samples={}
    for key in names:
        player.show(key.split('_')[0])
        readings=[]
        for _ in range(3):
            stamp,iso,actual,rgb,clip=m.shot(exp)
            if clip>=10 or stamp<=prev or (fixed and fixed!=(iso,actual)):
                raise ValueError('Clipping or inconsistent capture')
            fixed=(iso,actual)
            prev=stamp
            readings.append(rgb)
        check()
        samples[key]=readings
        print(key,np.median(readings,axis=0).round(6),flush=True)
    return dict(iso=iso,exposure_ns=actual,samples=samples)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exposure',type=int)
    parser.add_argument('--levels',nargs='+',default=['1000_start',*PATCHES,'100_repeat','0_end','1000_end'])
    args=parser.parse_args()
    if not m.ready(): raise RuntimeError('Start iTek RAW')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'pq.mkv'
        encode(path)
        player=Player(path,Path(tmp)/'ipc')
        try:
            report=capture(player,args.levels,args.exposure)
        finally:
            player.close()
    dest=m.STATE/'raw'/f'pq-{time.time_ns()}.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,indent=2))
    print(dest)


if __name__=='__main__':
    run()
