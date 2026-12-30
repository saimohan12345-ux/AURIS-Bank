/* AURIS Bank — shared speech helpers.
   Chrome's Web Speech recogniser has no Telugu model, so Telugu speech is
   recorded with MediaRecorder and transcribed on the server.  Spoken replies
   use the device voice when there is one and the server neural voice
   otherwise. Includes silence detection (VAD) and Web Audio chimes for hands-free mode. */
(function (global) {
  'use strict';

  function pickVoice(voices, lang) {
    if (!voices || !voices.length) return null;
    const base = (lang || 'en-IN').split('-')[0];
    return (
      voices.find((v) => v.lang === lang) ||
      voices.find((v) => v.lang && v.lang.replace('_', '-').startsWith(base + '-')) ||
      voices.find((v) => v.lang && v.lang.replace('_', '-').startsWith(base)) ||
      null
    );
  }

  function loadVoices() {
    if (!('speechSynthesis' in global)) return [];
    return global.speechSynthesis.getVoices() || [];
  }

  function hasVoiceFor(lang) {
    return !!pickVoice(loadVoices(), lang);
  }

  function pickMimeType() {
    if (typeof MediaRecorder === 'undefined') return '';
    const candidates = [
      'audio/webm;codecs=opus',
      'audio/webm',
      'audio/ogg;codecs=opus',
      'audio/mp4',
    ];
    for (const type of candidates) {
      if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(type)) return type;
    }
    return '';
  }

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return (meta && meta.content) || '';
  }

  function playBeep(type = 'start') {
    try {
      const AudioCtx = global.AudioContext || global.webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      if (type === 'start') {
        osc.frequency.setValueAtTime(587.33, ctx.currentTime); // D5
        osc.frequency.setValueAtTime(880, ctx.currentTime + 0.08); // A5
        gain.gain.setValueAtTime(0.12, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.22);
        osc.start(ctx.currentTime);
        osc.stop(ctx.currentTime + 0.22);
      } else if (type === 'stop') {
        osc.frequency.setValueAtTime(700, ctx.currentTime);
        osc.frequency.setValueAtTime(440, ctx.currentTime + 0.08);
        gain.gain.setValueAtTime(0.09, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.18);
        osc.start(ctx.currentTime);
        osc.stop(ctx.currentTime + 0.18);
      }
    } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------------
     Server recording + transcription with VAD (Voice Activity Detection)
     ------------------------------------------------------------------ */
  function createServerRecorder(options) {
    const lang = options.lang || 'en-IN';
    const url = options.url;
    const strings = options.strings || {};
    const maxMs = options.maxMs || 12000;

    let recorder = null;
    let stream = null;
    let chunks = [];
    let timer = null;
    let audioCtx = null;
    let analyser = null;
    let vadInterval = null;
    let speechDetected = false;
    let silenceStart = null;

    function cleanup() {
      if (timer) { clearTimeout(timer); timer = null; }
      if (vadInterval) { clearInterval(vadInterval); vadInterval = null; }
      if (audioCtx) {
        try { audioCtx.close(); } catch (e) {}
        audioCtx = null;
      }
      analyser = null;
      speechDetected = false;
      silenceStart = null;
      if (stream) {
        stream.getTracks().forEach((track) => track.stop());
        stream = null;
      }
    }

    async function transcribe(blob) {
      options.onStatus('processing_audio');
      const form = new FormData();
      const name = blob.type && blob.type.includes('ogg') ? 'clip.ogg' : 'clip.webm';
      form.append('audio', new File([blob], name, { type: blob.type || 'audio/webm' }));
      form.append('lang', (options.langCode || 'en'));
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'X-CSRFToken': getCsrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
        credentials: 'same-origin',
        body: form,
      });
      let data = {};
      try { data = await response.json(); } catch (error) { data = {}; }
      if (!response.ok || !data.ok || !data.text) {
        options.onError((data && data.message) || 'Speech recognition failed.');
        return;
      }
      options.onText(data.text);
    }

    async function start() {
      if (recorder && recorder.state === 'recording') return true;
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        options.onError('Microphone recording is not supported in this browser.');
        return false;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (error) {
        options.onError(strings.mic_denied || 'Microphone permission was denied.');
        return false;
      }
      const mimeType = pickMimeType();
      try {
        recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      } catch (error) {
        cleanup();
        options.onError('Microphone recording is not supported in this browser.');
        return false;
      }

      // Voice Activity Detection (silence detection)
      const recordingStartTime = Date.now();
      try {
        const AudioCtx = global.AudioContext || global.webkitAudioContext;
        if (AudioCtx) {
          audioCtx = new AudioCtx();
          const source = audioCtx.createMediaStreamSource(stream);
          analyser = audioCtx.createAnalyser();
          analyser.fftSize = 256;
          source.connect(analyser);

          const dataArr = new Uint8Array(analyser.frequencyBinCount);
          speechDetected = false;
          silenceStart = null;
          vadInterval = setInterval(() => {
            if (!analyser || !recorder || recorder.state !== 'recording') return;
            analyser.getByteFrequencyData(dataArr);
            let sum = 0;
            for (let i = 0; i < dataArr.length; i++) sum += dataArr[i];
            const avg = sum / dataArr.length;

            const recordingDuration = Date.now() - recordingStartTime;
            if (avg > 14) {
              speechDetected = true;
              silenceStart = null;
            } else if (speechDetected && recordingDuration >= 1500) {
              if (!silenceStart) {
                silenceStart = Date.now();
              } else if (Date.now() - silenceStart > 1400) {
                // User finished speaking, followed by 1.4s silence -> auto-commit!
                stop();
              }
            }
          }, 80);
        }
      } catch (vadErr) {
        /* VAD is optional enhancement */
      }

      chunks = [];
      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size) chunks.push(event.data);
      };
      recorder.onstop = async () => {
        cleanup();
        const blob = new Blob(chunks, { type: mimeType || 'audio/webm' });
        chunks = [];
        if (!blob.size) {
          options.onError(strings.no_speech || 'No speech was detected.');
          return;
        }
        try {
          await transcribe(blob);
        } catch (error) {
          options.onError('Speech recognition failed.');
        }
      };
      recorder.start();
      options.onStatus('recording');
      timer = setTimeout(() => stop(), maxMs);
      return true;
    }

    function stop() {
      if (timer) { clearTimeout(timer); timer = null; }
      if (vadInterval) { clearInterval(vadInterval); vadInterval = null; }
      if (recorder && recorder.state !== 'inactive') {
        try { recorder.stop(); } catch (error) { cleanup(); }
      } else {
        cleanup();
      }
    }

    function isRecording() {
      return !!recorder && recorder.state === 'recording';
    }

    return { start, stop, isRecording };
  }

  /* ------------------------------------------------------------------
     Spoken replies
     ------------------------------------------------------------------ */
  let currentAudio = null;

  function stopAudio() {
    if (currentAudio) {
      currentAudio.pause();
      currentAudio = null;
    }
    if ('speechSynthesis' in global) global.speechSynthesis.cancel();
  }

  function splitForSpeech(text, limit) {
    const chunks = [];
    let remaining = String(text).trim();
    while (remaining.length) {
      if (remaining.length <= limit) { chunks.push(remaining); break; }
      let cut = -1;
      for (const mark of ['. ', '? ', '! ', '। ', ', ']) {
        const idx = remaining.lastIndexOf(mark, limit);
        if (idx > Math.floor(limit / 3)) { cut = idx + mark.length; break; }
      }
      if (cut === -1) cut = limit;
      chunks.push(remaining.slice(0, cut).trim());
      remaining = remaining.slice(cut).trim();
    }
    return chunks.filter(Boolean);
  }

  function speakWithBrowser(text, lang) {
    return new Promise((resolve) => {
      if (!('speechSynthesis' in global)) { resolve(false); return; }
      const voice = pickVoice(loadVoices(), lang);
      const chunks = splitForSpeech(text, 220);
      let index = 0;
      const speakNext = () => {
        if (index >= chunks.length) { resolve(true); return; }
        const utterance = new SpeechSynthesisUtterance(chunks[index++]);
        utterance.lang = lang;
        utterance.rate = 1.0;
        utterance.pitch = 1.0;
        if (voice) utterance.voice = voice;
        utterance.onend = speakNext;
        utterance.onerror = () => { resolve(false); };
        global.speechSynthesis.speak(utterance);
      };
      speakNext();
    });
  }

  async function speakWithServer(text, lang, url) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCsrfToken(),
        'X-Requested-With': 'XMLHttpRequest',
      },
      credentials: 'same-origin',
      body: JSON.stringify({ text, lang: lang.split('-')[0] }),
    });
    if (!response.ok) throw new Error('server tts failed');
    const blob = await response.blob();
    if (!blob.size) throw new Error('empty audio');
    const url_ = URL.createObjectURL(blob);
    return new Promise((resolve, reject) => {
      currentAudio = new Audio(url_);
      currentAudio.onended = () => { URL.revokeObjectURL(url_); resolve(true); };
      currentAudio.onerror = () => { URL.revokeObjectURL(url_); reject(new Error('playback failed')); };
      currentAudio.play().catch(reject);
    });
  }

  async function speak(text, options) {
    const opts = options || {};
    if (!text) return false;
    const lang = opts.lang || 'en-IN';
    stopAudio();
    const useServer = opts.serverUrl && (opts.forceServer || !hasVoiceFor(lang));
    if (useServer) {
      try {
        await speakWithServer(text, lang, opts.serverUrl);
        return true;
      } catch (error) {
        /* fall through to device voice */
      }
    }
    try {
      return await speakWithBrowser(text, lang);
    } catch (error) {
      return false;
    }
  }

  global.SAISpeech = {
    pickVoice,
    loadVoices,
    hasVoiceFor,
    createServerRecorder,
    speak,
    stopAudio,
    splitForSpeech,
    playBeep,
  };
})(window);
