/* AURIS Bank — RAG doubt clarification client.
   Text is always available; speech uses the browser recogniser for English and
   Hindi and the server Whisper engine for languages the browser does not
   know (Telugu).  Spoken replies use the device voice when there is one. */
(function () {
  'use strict';

  const root = document.getElementById('doubtApp');
  if (!root) return;

  const askUrl = root.dataset.askUrl;
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  const chat = document.getElementById('doubtChat');
  const form = document.getElementById('doubtForm');
  const input = document.getElementById('doubtInput');
  const status = document.getElementById('doubtStatus');
  const sendButton = document.getElementById('doubtSend');
  const micButton = document.getElementById('doubtMic');
  const speakButton = document.getElementById('doubtSpeak');
  const optionsWrap = document.getElementById('doubtOptionsWrap');
  const optionsWrapInner = document.getElementById('doubtOptions');
  const otpPanel = document.getElementById('doubtOtpPanel');
  const otpForm = document.getElementById('doubtOtpForm');
  const otpInput = document.getElementById('doubtOtp');
  const otpNote = document.getElementById('doubtOtpNote');

  const urls = {
    ask: askUrl,
    transcribe: root.dataset.sttUrl,
    speak: root.dataset.speakUrl,
    disputeConfirm: root.dataset.disputeConfirmUrl,
  };

  const bcp47 = root.dataset.lang || 'en-IN';
  const langCode = root.dataset.langCode || bcp47.split('-')[0];
  let useServerStt = root.dataset.sttMode === 'server';

  let speakReplies = true;
  let recognition = null;
  let listening = false;
  let heardTranscript = false;
  let recorder = null;

  const ui = {};
  try {
    Object.assign(ui, JSON.parse(root.dataset.ui || '{}'));
  } catch (error) { /* keep the defaults */ }

  function setStatus(text) {
    if (status) status.textContent = text;
  }

  function clearOptions() {
    if (!optionsWrapInner) return;
    optionsWrapInner.innerHTML = '';
    if (optionsWrap) optionsWrap.classList.add('d-none');
  }

  function renderOptions(options) {
    clearOptions();
    if (!optionsWrapInner || !options || !options.length) return;
    options.forEach((option, index) => {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'btn btn-sm btn-sai-soft';
      chip.textContent = `${index + 1}. ${option.name}`;
      chip.addEventListener('click', () => ask(option.id));
      optionsWrapInner.appendChild(chip);
    });
    if (optionsWrap) optionsWrap.classList.remove('d-none');
  }

  function showOtpPanel(show, note) {
    if (!otpPanel) return;
    otpPanel.classList.toggle('d-none', !show);
    if (show && note && otpNote) otpNote.textContent = note;
    if (show && otpInput) otpInput.focus();
  }

  function addBubble(role, text, sources) {
    const wrap = document.createElement('div');
    wrap.className = 'chat-bubble ' + (role === 'user' ? 'is-user' : 'is-assistant');

    const avatar = document.createElement('div');
    avatar.className = 'chat-bubble__avatar';
    avatar.innerHTML = role === 'user'
      ? '<i class="bi bi-person"></i>' : '<i class="bi bi-stars"></i>';

    const body = document.createElement('div');
    body.className = 'chat-bubble__body';
    body.textContent = text;

    if (sources && sources.length) {
      const sourceBox = document.createElement('div');
      sourceBox.className = 'chat-bubble__source';
      const seen = new Set();
      const names = [];
      sources.forEach((source) => {
        const name = `${source.title}${source.version ? ' (v' + source.version + ')' : ''}`;
        if (!seen.has(name)) { seen.add(name); names.push(name); }
      });
      sourceBox.textContent = 'Sources: ' + names.join(' · ');
      body.appendChild(sourceBox);
    }

    const time = document.createElement('div');
    time.className = 'chat-bubble__time';
    time.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    body.appendChild(time);

    wrap.appendChild(avatar);
    wrap.appendChild(body);
    chat.appendChild(wrap);
    chat.scrollTop = chat.scrollHeight;
  }

  const BCP47 = { en: 'en-IN', hi: 'hi-IN', te: 'te-IN' };

  function speak(text, lang) {
    if (!speakReplies || !text) return;
    const tag = BCP47[lang || langCode] || bcp47;
    if (window.SAISpeech) {
      window.SAISpeech.speak(text, { lang: tag, serverUrl: urls.speak });
      return;
    }
    if (!('speechSynthesis' in window)) return;
    try {
      const utterance = new SpeechSynthesisUtterance(String(text));
      utterance.lang = tag;
      window.speechSynthesis.speak(utterance);
    } catch (error) { /* unavailable */ }
  }

  function addSkeletonBubble() {
    if (!chat) return null;
    const wrap = document.createElement('div');
    wrap.className = 'chat-bubble is-assistant';
    wrap.innerHTML =
      '<div class="chat-bubble__avatar"><i class="bi bi-stars"></i></div>' +
      '<div class="chat-bubble__body" style="min-width:190px;">' +
      '<span class="skeleton d-block mb-2" style="width:92%;"></span>' +
      '<span class="skeleton d-block mb-2" style="width:76%;"></span>' +
      '<span class="skeleton d-block" style="width:48%;"></span>' +
      '</div>';
    chat.appendChild(wrap);
    chat.scrollTop = chat.scrollHeight;
    return wrap;
  }

  async function ask(question) {
    question = (question || '').trim();
    if (!question) return;
    addBubble('user', question);
    if (input) input.value = '';
    clearOptions();
    showOtpPanel(false);
    setStatus(ui.retrieving || 'Retrieving approved documents…');
    if (sendButton) sendButton.disabled = true;
    const skeleton = addSkeletonBubble();

    try {
      const response = await fetch(urls.ask, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrf,
          'X-Requested-With': 'XMLHttpRequest',
        },
        credentials: 'same-origin',
        body: JSON.stringify({ question, lang: langCode }),
      });
      const data = await response.json();
      if (skeleton) skeleton.remove();
      if (!response.ok) {
        addBubble('assistant', data.message || ui.unavailable || 'The assistant is unavailable right now.');
        setStatus(data.message || ui.unavailable || 'Please try again.');
      } else {
        addBubble('assistant', data.answer, data.sources);
        speak(data.speech || data.answer, data.lang);
        renderOptions(data.options);
        showOtpPanel(!!data.requires_otp, ui.confirm_dispute_sub);
        setStatus(data.grounded
          ? (ui.answered || 'Answered from the approved knowledge base.')
          : (ui.limitation || 'No approved source covered this question — the limitation was disclosed.'));
      }
    } catch (error) {
      if (skeleton) skeleton.remove();
      addBubble('assistant', ui.network_error || 'I could not reach the knowledge base.');
      setStatus(ui.network_error || 'Network error. Please try again.');
    } finally {
      if (sendButton) sendButton.disabled = false;
    }
  }

  if (form) {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      ask(input ? input.value : '');
    });
  }

  if (otpForm) {
    otpForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const code = ((otpInput && otpInput.value) || '').replace(/\D/g, '').slice(0, 6);
      if (code.length !== 6) {
        if (otpNote) otpNote.textContent = ui.otp_label || 'Enter the six digit code.';
        return;
      }
      if (otpInput) otpInput.value = '';
      setStatus(ui.processing_audio || 'Processing…');
      try {
        const response = await fetch(urls.disputeConfirm, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrf,
            'X-Requested-With': 'XMLHttpRequest',
          },
          credentials: 'same-origin',
          body: JSON.stringify({ otp: code }),
        });
        const data = await response.json();
        addBubble('assistant', data.message || ui.unavailable || 'The assistant is unavailable right now.');
        speak(data.speech || data.message, data.lang);
        if (data.ok) {
          showOtpPanel(false);
          clearOptions();
        } else {
          if (otpNote) otpNote.textContent = data.message || (ui.dispute_invalid_code || 'That code is not correct.');
        }
        setStatus(data.message || '');
      } catch (error) {
        setStatus(ui.network_error || 'Network error. Please try again.');
      }
    });
  }

  document.querySelectorAll('[data-question]').forEach((button) => {
    button.addEventListener('click', () => ask(button.dataset.question));
  });

  if (speakButton) {
    const onLabel = `<i class="bi bi-volume-up"></i> ${ui.speak_on || 'Voice replies on'}`;
    const offLabel = `<i class="bi bi-volume-mute"></i> ${ui.speak_off || 'Voice replies off'}`;
    speakButton.innerHTML = onLabel;
    speakButton.addEventListener('click', () => {
      speakReplies = !speakReplies;
      speakButton.innerHTML = speakReplies ? onLabel : offLabel;
      if (!speakReplies && window.SAISpeech) window.SAISpeech.stopAudio();
    });
  }

  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    if (micButton && !useServerStt) {
      micButton.disabled = true;
      micButton.title = 'Speech recognition is not supported in this browser';
    }
  } else {
    recognition = new SpeechRecognition();
    recognition.lang = bcp47;
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => {
      listening = true;
      heardTranscript = false;
      micButton.classList.add('btn-sai');
      setStatus(ui.listening_question || 'Listening… speak your question.');
    };
    recognition.onresult = (event) => {
      const text = event.results[0][0].transcript;
      heardTranscript = true;
      if (input) input.value = text;
      setStatus(ui.transcribing || 'Transcribing…');
    };
    recognition.onerror = (event) => {
      listening = false;
      micButton.classList.remove('btn-sai');
      if (event.error === 'not-allowed') {
        setStatus(ui.mic_denied || 'Microphone permission was denied.');
      } else if (event.error === 'language-not-supported') {
        useServerStt = true;
        setStatus(ui.server_speech || 'Server speech recognition is used for this language.');
      } else {
        setStatus(ui.unavailable || 'Speech recognition failed. Please type your question.');
      }
    };
    recognition.onend = () => {
      listening = false;
      micButton.classList.remove('btn-sai');
      if (heardTranscript && input && input.value.trim()) ask(input.value);
      else if (!heardTranscript) setStatus(ui.no_speech || 'No speech detected. You can type your question.');
      else setStatus(ui.you_can_type || 'You can type your question.');
    };
  }

  function startServerListening() {
    if (!window.SAISpeech || !urls.transcribe) {
      setStatus(ui.server_speech || 'Server speech recognition is not configured.');
      return;
    }
    if (!recorder) {
      recorder = window.SAISpeech.createServerRecorder({
        lang: bcp47,
        langCode,
        url: urls.transcribe,
        strings: ui,
        onStatus: (state) => {
          if (state === 'recording') setStatus(ui.recording || 'Recording… speak now');
          else if (state === 'processing_audio') setStatus(ui.processing_audio || 'Processing your audio…');
        },
        onText: (text) => {
          if (input) input.value = text;
          ask(text);
        },
        onError: (message) => {
          setStatus(message || ui.no_speech || 'No speech detected. You can type your question.');
        },
      });
    }
    recorder.start();
  }

  if (micButton) {
    micButton.addEventListener('click', () => {
      if (window.SAISpeech) window.SAISpeech.stopAudio();
      if (useServerStt) {
        if (recorder && recorder.isRecording()) recorder.stop();
        else startServerListening();
        return;
      }
      if (!recognition) return;
      if (listening) { recognition.stop(); return; }
      try { recognition.start(); } catch (error) { /* already running */ }
    });
  }
})();
