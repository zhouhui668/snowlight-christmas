"""Render The Lantern Waltz, an original 24-bar score for Snowlight.

python3 source/score.py /path/to/score.wav   # requires NumPy
"""

import math
from pathlib import Path
import sys
import wave

import numpy as np

SR = 44100
BEAT = 60 / 94
BARS = 24
N = round((BARS * 3 * BEAT + 0.044) * SR)
TAU = 2 * math.pi
rng = np.random.default_rng(12612)
key = {'C':0,'C#':1,'D':2,'Eb':3,'E':4,'F':5,'F#':6,'G':7,'Ab':8,'A':9,'Bb':10,'B':11}

# Melody durations are quarter-note beats in 3/4. The notes with cutoffs make
# space for the bell's natural decay, especially at the ends of the phrases.
melody = [
    [('A4',.5),('D5',.5),('F#5',.5),('A5',1.5)],
    [('E5',1),('G5',.5),('A5',.5),('C#6',1)],
    [('D6',1.5),('C#6',.5),('B5',1)],
    [('A5',1),('F#5',.5),('E5',.5),('F#5',1)],
    [('G5',.75),('B5',.75),('D6',1),('G6',.5)],
    [('F#6',1),('E6',.5),('D6',.5),('A5',1)],
    [('B5',.5),('G5',.5),('E5',1),('G5',1)],
    [('A5',1.75),(None,.75),('E5',.5)],
    [('F#5',.5),('A5',.5),('D6',1.5),('E6',.5)],
    [('F#6',.75),('E6',.75),('C#6',1.5)],
    [('D6',.5),('F#6',.5),('B6',1),('A6',1)],
    [('G6',.75),('F#6',.75),('D6',1.5)],
    [('Bb5',.5),('D6',.5),('G6',1.5),('F6',.5)],
    [('F#6',1),('E6',.5),('D6',.5),('A5',1)],
    [('B5',1),('D6',.75),('C#6',.75),('B5',.5)],
    [('A5',1.5),('E5',.5),(None,1)],
    [('A4',.5),('D5',.5),('F#5',.5),('A5',1.5)],
    [('B5',.75),('A5',.75),('G5',.5),('E5',1)],
    [('F#5',.5),('B5',.5),('D6',1.5),('C#6',.5)],
    [('B5',.75),('A5',.75),('F#5',.5),('E5',1)],
    [('G5',.5),('B5',.5),('D6',.75),('B5',.75),('G5',.5)],
    [('A5',1),('E5',.5),('F#5',.5),('C#5',1)],
    [('D5',1.5),('A4',.5),('F#5',1)],
    [('E5',.5),('D5',1.5),(None,1)],
]

# Bass followed by a smooth three-part voicing. The borrowed G minor in
# bar 13 is answered by D major, with C# held over the final dominant.
harmony = [
    ('D2','F#3','A3','E4'), ('C#3','E3','G3','A3'), ('B2','F#3','A3','D4'), ('A2','F#3','A3','C#4'),
    ('G2','G3','B3','D4'), ('F#2','A3','D4','E4'), ('E2','G3','B3','D4'), ('A2','G3','B3','C#4'),
    ('D2','A3','D4','F#4'), ('C#3','A3','C#4','E4'), ('B2','F#3','A3','D4'), ('G2','G3','B3','D4'),
    ('G2','G3','Bb3','D4'), ('F#2','A3','D4','E4'), ('E2','G3','B3','D4'), ('A2','G3','A3','C#4'),
    ('D2','F#3','A3','E4'), ('C#3','E3','G3','B3'), ('B2','F#3','A3','D4'), ('A2','F#3','A3','C#4'),
    ('G2','A3','B3','D4'), ('A2','E3','G3','C#4'), ('D2','F#3','A3','D4'), ('D2','F#3','A3','E4'),
]


def frequency(note, octave=0):
    midi = key[note[:-1]] + (int(note[-1])+1+octave)*12
    return 440 * 2**((midi-69)/12)


def bell(f, t, length):
    phase = TAU * f * t
    tone = np.zeros_like(t)
    for ratio, volume, decay in ((1,.91,1.52),(2.004,.26,.56),(3.001,.12,.33),
                                 (4.009,.122,.29),(5.423,.072,.155),(8.211,.045,.080)):
        tone += volume*np.sin(phase*ratio+.4)*np.exp(-t/decay)
    return tone * (1-np.exp(-t/.008)) * np.exp(-np.maximum(0,t-length)*1.6)


def felt(f, t, length):
    tone = np.zeros_like(t)
    for k,volume in enumerate((.83,.34,.15,.071,.037,.023),1):
        p = TAU * f * k * math.sqrt(1+.00052*k*k) * t
        tone += volume*(.52*np.sin(p)+.48*np.sin(p*1.00124+.14*k)) * np.exp(-t*(.68+.72*k))
    thud = rng.normal(0, .027, len(t))*np.exp(-t*99)
    return (tone+thud)*(1-np.exp(-t/.007)) * np.exp(-np.maximum(0,t-length)*6.5)


def strings(f, t, length):
    fade = np.clip(t / .38, 0, 1)
    env = fade**1.8 * np.exp(-np.maximum(0,t-length)/.40)
    tone = np.zeros_like(t)
    for tuning, phase, vibrato in ((.9988,.1,4.76),(1.0015,1.29,5.23)):
        wav = TAU*f*t*tuning + .117*np.sin(TAU*vibrato*t+phase)*fade
        for k, v in enumerate((.41,.23,.17,.10,.045,.027,.014,.007),1):
            tone += np.sin(wav*k+phase+k*.28) * v
    return tone * env * (.91+.09*np.sin(TAU*.71*t))


def woodwind(f, t, length):
    env = (1-np.exp(-t/.09))*np.exp(-np.maximum(0,t-length)/.16)
    p = TAU*f*t+.22*np.sin(TAU*5.36*t)*(1-np.exp(-t/.31))
    return env*(.81*np.sin(p)+.12*np.sin(p*2)+.052*np.sin(p*3-.6))


dry = np.zeros((2, N), dtype=np.float64)
room = np.zeros_like(dry)


def play(voice, pitch, beat, duration, amount, balance=0., octaves=0):
    at = round((beat*BEAT+.044)*SR)
    length = max(.08,duration*BEAT)
    release = 1.36 if voice is bell or voice is strings else .62
    frames = min(N-at, int(SR*(length+release)))
    if frames <= 0 or at < 0:
        return
    t = np.arange(frames)/SR
    note = voice(frequency(pitch,octaves),t,length)*amount
    # Finish each finite sample at a zero gain, including the end of the loop.
    note[-min(1100,frames):] *= np.linspace(1,0,min(1100,frames))
    pans = (math.sqrt((1-balance)/2), math.sqrt((1+balance)/2))
    for channel,loudness in enumerate(pans):
        dry[channel,at:at+frames] += note*loudness
        room[channel,at:at+frames] += note*loudness*(.35 if voice is bell else .24)


for bar,phrase in enumerate(melody):
    end = bar*3
    for i,(pitch, length) in enumerate(phrase):
        if pitch:
            expr = (.86 if bar>=20 else .96+bar*.004) * (1 if i==0 else .86+.17*rng.random())
            play(bell,pitch,end+.012*(i%2),length*.89,.158*expr,.18)
            if bar in (4,5,8,10,12,13,16,20,22) and i==0:
                play(bell,pitch,end+.047,length,.033*expr,-.39,1)
            if 8 <= bar < 16 and (i == 0 or length >= .95):
                play(woodwind,pitch,end+.06,length*.78,.031*expr,-.28,-1)
        end += length
    bass,*upper=harmony[bar]
    gain = (1.13 if 8<=bar<16 else .90 if bar>20 else 1.)
    play(felt,bass,bar*3,.83,.171*gain,-.24)
    if bar not in (0,7,15,23):
        play(felt,bass,bar*3+.025,.51,.034*gain,-.24,1)
    for i, pitch in enumerate(upper):
        balance = (-.43,-.14,.28)[i]
        play(strings,pitch,bar*3+.024*i,2.77,.029*gain,balance)
        play(felt,pitch,bar*3+.97+.069*i,.73,.081*gain,balance)
        play(felt,pitch,bar*3+1.97+.052*i,.63,.057*gain,balance)
        if i==2 and bar in (0,3,7,11,15,19,21):
            play(bell,pitch,bar*3+2.49,.37,.047,-.36,1)

# A harp-like pickup coincides with the lid lifting.
for time,note,velocity in [(0,'D4',.074),(.15,'A4',.057),(.28,'D5',.052),(.40,'F#5',.049),(.55,'A5',.045),(.74,'D6',.038)]:
    play(bell,note,time,.38,velocity,-.38+time*.88)

# Early reflections and stereo room decay. Process in frequency space to
# keep rendering fast and preserve the original instrument transients.
taps = int(SR*2.35)
fft_size = 1 << (N+taps-1).bit_length()
wets = np.zeros_like(dry)
for channel in range(2):
    ir = np.zeros(taps)
    for time,gain in ((.031,.15),(.067,.20),(.121,.12),(.171,.14),(.264,.07)):
        ir[round(SR*(time+channel*.0081))] = gain
    count = 2250
    indices = rng.integers(round(SR*.19),taps,count)
    for index in indices:
        val = index/SR
        ir[index] += rng.uniform(-1,1)*.063*np.exp(-1.72*val)
    wet = np.fft.irfft(np.fft.rfft(room[channel]*.84+room[1-channel]*.16,fft_size)*np.fft.rfft(ir,fft_size),fft_size)
    wets[channel] = wet[:N] + np.pad(wet[N:N+taps],(0,N-taps))

audio = np.tanh((dry+wets*.81)*1.26)
# The last chord leaves a little trailing room before the downbeat restarts.
fade = int(.27*SR)
audio[:,-fade:] *= np.linspace(1,.13,fade)**1.56
attack = round(.026*SR)
audio[:,:attack] *= np.linspace(0,1,attack)
audio *= .80 / max(.62,np.max(np.abs(audio)))
pcm = (np.clip(audio.T,-1,1)*32767).astype('<i2').tobytes()
path=Path(sys.argv[-1])
with wave.open(str(path),'wb') as out:
    out.setnchannels(2)
    out.setsampwidth(2)
    out.setframerate(SR)
    out.writeframes(pcm)
print(f'{path} — {N/SR:.2f} seconds, stereo {SR} Hz')
