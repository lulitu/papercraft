"""Exercise the video reviewer on known moving, discontinuous and variable-rate clips.

    python -I -B tests/review_video.py

Needs ffmpeg, ffprobe and Pillow. All clips and reviews stay in a temporary folder.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/papercraft/scripts/review_video.py'
W, H = 192, 260  # native thumbnail size keeps the synthetic stripe on pixel boundaries


def clip(path, frames, *options):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', '8', '-i', 'pipe:0', *options, '-c:v', 'ffv1', '-pix_fmt', 'bgr0', str(path)]
    subprocess.run(cmd, input=b''.join(frames), check=True)
    return path


def run(path, out, *args, error=None):
    r = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), str(path), '--out', str(out), *args],
                       capture_output=True, text=True, timeout=60)
    if error:
        assert r.returncode and error in r.stderr and 'Traceback' not in r.stderr, r.stderr
        return
    assert r.returncode == 0, r.stderr
    info = json.loads((out / 'review.json').read_text(encoding='utf-8'))
    for file in info['sheets'] + list(info['strips']):
        with Image.open(out / file) as im:
            im.verify()
    return info


def checks(base):
    black = bytes(W * H * 3)
    white = b'\xff' * len(black)
    # A white stripe moves one width per frame and wraps. High pixel change, steady speed through the join.
    frames = []
    for i in range(24):
        row = bytes(24 * i) + b'\xff' * 24 + bytes(24 * (23 - i))
        frames.append(row * H)
    film = clip(base / 'moving stripe.mkv', frames, '-f', 'lavfi', '-i', 'sine=duration=3', '-c:a', 'pcm_s16le')
    out = base / 'first take'
    r = run(film, out, '--loop', '--at', '1', '--at', '0')
    assert r['frames'] == 24 and r['audio'] == ['pcm_s16le'] and r['seconds'] == 3
    assert r['samples'] == [[4 * i, i / 2] for i in range(6)]
    assert r['strips']['beat-01.jpg'] == list(range(4, 12))
    assert r['strips']['beat-02.jpg'] == [0, 1, 2, 3]
    assert r['strips']['loop.jpg'] == [20, 21, 22, 23, 0, 1, 2, 3]
    d = r['loop_rgb']
    assert all(x == 255 * 2 / 24 for x in d['before'] + [d['join']] + d['after']), d
    with Image.open(out / 'loop.jpg') as im:
        # Check the actual wrap from right to left in the fourth and fifth pictures.
        cell = im.width // 8
        y, x = im.height // 2, 4 * cell
        assert min(im.getpixel((x - 10, y))) > 220 and min(im.getpixel((x + 10, y))) > 220
        assert max(im.getpixel((x + cell // 2, y))) < 30
    previous = (out / 'review.json').read_bytes()
    run(film, out, error='new or empty')
    assert previous == (out / 'review.json').read_bytes()
    print('ok  moving loop, audio, consecutive frames, strip order and earlier reviews')

    jump = clip(base / 'jump.mkv', [black] * 340 + [white] * 60)
    r = run(jump, base / 'jump', '--loop')
    assert r['loop_rgb'] == dict(before=[0, 0, 0], join=255, after=[0, 0, 0])
    assert len(r['sheets']) == 4 and len(r['samples']) == 100 and not r['audio']
    assert r['samples'][-1] == [396, 49.5]
    print('ok  sharp cut at the join, deliberate holds, silent clip, 100 samples across pages')

    uneven = clip(base / 'uneven.mkv', frames[:7], '-vf', 'setpts=N+2*floor(N/2)', '-fps_mode', 'passthrough')
    r = run(uneven, base / 'uneven')
    assert r['samples'] == [[0, 0], [2, 0.5], [4, 1], [6, 1.5]], r['samples']
    assert not r['strips'] and 'loop_rgb' not in r
    tiny = clip(base / 'tiny.mkv', [black, white, black])
    r = run(tiny, base / 'tiny', '--rate', '60', '--loop')
    assert len(r['samples']) == 3 and r['loop_rgb']['join'] == 0
    print('ok  variable timestamps, high sampling rate, repeated loop endpoint')

    invalid = base / 'empty.mov'
    invalid.write_bytes(b'')
    fail = base / 'failed review'
    run(invalid, fail, error='error:')
    run(film, fail, '--rate', '0', error='positive')
    run(film, fail, '--rate', 'nan', error='finite')
    run(film, fail, '--at', '4', error='outside')
    single = clip(base / 'one.mkv', [black])
    run(single, fail, '--loop', error='two frames')
    assert not fail.exists()
    print('ok  invalid input, rate, time and one-frame loops leave no misleading output')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='pc_review_') as tmp:
        checks(Path(tmp))
