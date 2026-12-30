/* AURIS Bank — voice assistant client.
   Browser Web Speech API for speech-to-text (English, Hindi), server Whisper
   for languages the browser cannot recognise (Telugu) or as a universal fallback,
   SpeechSynthesis or the server neural voice for spoken replies.
   Features 100% hands-free conversational mode, silence detection (VAD), and
   multilingual speaking language switching (English, Hindi, Telugu). */
(function () {
  'use strict';

  const root = document.getElementById('voiceApp');
  if (!root) return;

  const csrfToken = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
  const orb = document.getElementById('voiceOrb');
  const statusEl = document.getElementById('voiceStatus');
  const transcriptEl = document.getElementById('voiceTranscript');
  const chatEl = document.getElementById('voiceChat');
  const form = document.getElementById('voiceForm');
  const input = document.getElementById('voiceInput');
  const chipsWrap = document.getElementById('voiceChips');
  const otpPanel = document.getElementById('otpPanel');
  const otpForm = document.getElementById('otpForm');
  const otpInput = document.getElementById('otpInput');
  const otpError = document.getElementById('otpError');
  const actionWrap = document.getElementById('voiceAction');
  const micWarning = document.getElementById('micWarning');
  const speakToggle = document.getElementById('speakToggle');

  // Dynamic language & hands-free elements
  const stageLangSelect = document.getElementById('stageLangSelect');
  const topbarLangLabel = document.getElementById('topbarLangLabel');
  const voiceLangMenu = document.getElementById('voiceLangMenu');
  const pageHeadLang = document.getElementById('pageHeadLang');
  const handsFreeToggle = document.getElementById('handsFreeToggle');
  const handsFreeLabel = document.getElementById('handsFreeLabel');
  const handsFreeIcon = document.getElementById('handsFreeIcon');
  const handsFreeBanner = document.getElementById('handsFreeBanner');
  const handsFreeBannerText = document.getElementById('handsFreeBannerText');
  const speakingLangText = document.getElementById('speakingLangText');

  const urls = {
    command: root.dataset.commandUrl,
    confirm: root.dataset.confirmUrl,
    clarify: root.dataset.clarifyUrl,
    disputeConfirm: root.dataset.disputeConfirmUrl,
    transcribe: root.dataset.sttUrl,
    speak: root.dataset.speakUrl,
    language: root.dataset.langUrl || '/voice/language/',
  };

  const BCP47 = { en: 'en-IN', hi: 'hi-IN', te: 'te-IN' };
  let bcp47 = root.dataset.lang || 'en-IN';
  let langCode = root.dataset.langCode || bcp47.split('-')[0];

  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let listening = false;
  let finalTranscript = '';
  let speechSilenceTimer = null;
  let busy = false;
  let rawSpeechText = '';

  function maskOtpInText(str) {
    if (!str || typeof str !== 'string') return str || '';
    // Mask 6-digit numbers or spaced sequences of 6 digits with stars
    return str.replace(/\b\d(?:\s*\d){5}\b/g, '******');
  }
  let speakReplies = true;
  let recorder = null;
  // Use browser SpeechRecognition for live typing while speaking (te-IN, hi-IN, en-IN).
  // Falls back to server Whisper STT if browser lacks SpeechRecognition or language support.
  let useServerStt = !SpeechRecognition;
  let otpKind = 'transfer';

  // 100% Hands-free state
  let handsFreeActive = false;
  try {
    handsFreeActive = localStorage.getItem('sai_hands_free') === '1';
  } catch (e) {
    handsFreeActive = false;
  }
  let handsFreeTimer = null;

  let listeningShort = root.dataset.listeningShort || 'Listening…';
  const statusLabels = {
    idle: root.dataset.statusIdle || 'Tap the orb and speak',
    listening: root.dataset.statusListening || 'Listening… speak now',
    thinking: root.dataset.statusThinking || 'Understanding your request…',
    speaking: root.dataset.statusSpeaking || 'Speaking…',
  };
  const ui = {};
  try {
    Object.assign(ui, JSON.parse(root.dataset.ui || '{}'));
  } catch (error) { /* keep defaults */ }

  const langChips = document.querySelectorAll('[data-lang-chip]');
  const otpBoxesWrap = document.getElementById('voiceOtpBoxes');
  const otpInputLabel = document.getElementById('otpInputLabel');
  const otpPlaceholder = document.getElementById('otpPlaceholder');
  const successCard = document.getElementById('voiceSuccessCard');
  const successText = document.getElementById('voiceSuccessText');
  let currentRequiresPin = false;

  function syncOtpPlaceholder() {
    if (!otpPlaceholder || !otpPanel) return;
    const visible = otpPanel.classList.contains('is-visible');
    const successVisible = successCard && !successCard.classList.contains('d-none');
    otpPlaceholder.classList.toggle('d-none', visible || successVisible);
  }

  function setStatus(state, message) {
    if (statusEl) {
      statusEl.innerHTML = `<span class="dot"></span>${message || statusLabels[state] || state}`;
      statusEl.classList.toggle('is-error', state === 'error');
    }
    if (orb) {
      orb.classList.toggle('is-listening', state === 'listening');
      orb.classList.toggle('is-thinking', state === 'thinking');
      orb.classList.toggle('is-speaking', state === 'speaking');
      orb.classList.toggle('is-error', state === 'error');
      orb.setAttribute('aria-pressed', state === 'listening' ? 'true' : 'false');
    }
  }

  function showWarning(message) {
    if (!micWarning) return;
    micWarning.classList.remove('d-none');
    micWarning.textContent = message;
  }

  function addBubble(role, text, sources) {
    if (!chatEl) return;
    const wrap = document.createElement('div');
    wrap.className = 'chat-bubble ' + (role === 'user' ? 'is-user' : 'is-assistant');

    const avatar = document.createElement('div');
    avatar.className = 'chat-bubble__avatar';
    avatar.innerHTML = role === 'user'
      ? '<i class="bi bi-person"></i>' : '<i class="bi bi-stars"></i>';

    const body = document.createElement('div');
    body.className = 'chat-bubble__body';
    body.textContent = maskOtpInText(text);

    if (sources && sources.length) {
      const sourceBox = document.createElement('div');
      sourceBox.className = 'chat-bubble__source';
      const names = sources.map((source) => `${source.title} (v${source.version || '1.0'})`);
      sourceBox.textContent = 'Source: ' + Array.from(new Set(names)).join(' · ');
      body.appendChild(sourceBox);
    }

    const time = document.createElement('div');
    time.className = 'chat-bubble__time';
    time.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    body.appendChild(time);

    wrap.appendChild(avatar);
    wrap.appendChild(body);
    chatEl.appendChild(wrap);
    chatEl.scrollTop = chatEl.scrollHeight;
  }

  async function speak(text, lang) {
    if (!speakReplies || !text) return false;
    const effectiveLang = lang || langCode || 'en';
    const tag = BCP47[effectiveLang] || bcp47;
    const forceServer = effectiveLang === 'te' || (effectiveLang === 'hi' && root.dataset.serverTts === 'true');
    setStatus('speaking');
    try {
      if (window.SAISpeech) {
        return await window.SAISpeech.speak(text, {
          lang: tag,
          serverUrl: urls.speak,
          forceServer: forceServer,
        });
      }
      if (!('speechSynthesis' in window)) return false;
      return await new Promise((resolve) => {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.lang = tag;
        utterance.onend = () => resolve(true);
        utterance.onerror = () => resolve(false);
        window.speechSynthesis.speak(utterance);
      });
    } catch (error) {
      return false;
    }
  }

  function clearOptions() {
    if (!chipsWrap) return;
    chipsWrap.querySelectorAll('[data-dynamic]').forEach((chip) => chip.remove());
  }

  function renderOptions(options) {
    clearOptions();
    if (!chipsWrap || !options || !options.length) return;
    options.forEach((option, index) => {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'voice-chip';
      chip.dataset.dynamic = 'true';
      chip.textContent = `${index + 1}. ${option.name} (${option.masked_account})`;
      chip.addEventListener('click', () => {
        if (option.kind === 'dispute' || option.kind === 'reason') sendCommand(option.id);
        else clarify(option.id);
      });
      chipsWrap.appendChild(chip);
    });
  }

  function showAction(url, label) {
    if (!actionWrap) return;
    actionWrap.innerHTML = '';
    if (!url) return;
    const link = document.createElement('a');
    link.href = url;
    link.className = 'btn btn-sai btn-sm mt-3';
    link.innerHTML = `<i class="bi bi-box-arrow-up-right me-1"></i>${label || 'Open page'}`;
    actionWrap.appendChild(link);
  }

  // ------------------------------------------------------------------
  // 100% Hands-Free Mode helpers
  // ------------------------------------------------------------------
  function updateHandsFreeUI() {
    if (!handsFreeToggle) return;
    if (handsFreeActive) {
      handsFreeToggle.className = 'btn btn-sm btn-success d-inline-flex align-items-center gap-2 hands-free-active';
      handsFreeToggle.setAttribute('aria-pressed', 'true');
      if (handsFreeLabel) handsFreeLabel.textContent = ui.hands_free_on || 'Hands-Free: ON';
      if (handsFreeIcon) handsFreeIcon.className = 'bi bi-broadcast';
      if (handsFreeBanner) handsFreeBanner.classList.remove('d-none');
    } else {
      handsFreeToggle.className = 'btn btn-sm btn-outline-light d-inline-flex align-items-center gap-2';
      handsFreeToggle.setAttribute('aria-pressed', 'false');
      if (handsFreeLabel) handsFreeLabel.textContent = ui.hands_free_off || 'Hands-Free: OFF';
      if (handsFreeIcon) handsFreeIcon.className = 'bi bi-broadcast';
      if (handsFreeBanner) handsFreeBanner.classList.add('d-none');
    }
  }

  function scheduleHandsFreeListen(delayMs) {
    if (!handsFreeActive) return;
    if (handsFreeTimer) clearTimeout(handsFreeTimer);
    handsFreeTimer = setTimeout(() => {
      handsFreeTimer = null;
      if (handsFreeActive && !busy && !listening) {
        startListening();
      }
    }, delayMs || 350);
  }

  async function setHandsFree(active) {
    handsFreeActive = active;
    try {
      localStorage.setItem('sai_hands_free', active ? '1' : '0');
    } catch (e) { /* ignore */ }
    updateHandsFreeUI();

    if (active) {
      // Prompt for microphone permission directly on user gesture if needed
      try {
        if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
          const testStream = await navigator.mediaDevices.getUserMedia({ audio: true });
          testStream.getTracks().forEach((track) => track.stop());
        }
      } catch (err) {
        showWarning(ui.mic_denied || 'Microphone permission was denied. Please allow microphone access.');
        handsFreeActive = false;
        updateHandsFreeUI();
        return;
      }

      // Audible spoken announcement confirming hands-free is active and listening
      const welcomeMsg = langCode === 'hi'
        ? 'हैंड्स-फ्री मोड चालू है। मैं आपको सुन रहा हूँ। आप क्या करना चाहते हैं?'
        : (langCode === 'te'
          ? 'హ్యాండ్స్-ఫ్రీ మోడ్ ఆన్ చేయబడింది. నేను వింటున్నాను. నేను మీకు ఎలా సహాయపడగలను?'
          : 'Hands-free mode is on. I am listening to you now.');

      addBubble('assistant', welcomeMsg);
      if (transcriptEl) {
        transcriptEl.textContent = welcomeMsg;
        transcriptEl.classList.remove('is-muted');
      }

      await speak(welcomeMsg, langCode);
      startListening();
    } else {
      if (handsFreeTimer) {
        clearTimeout(handsFreeTimer);
        handsFreeTimer = null;
      }
      stopListening();
      const byeMsg = langCode === 'hi'
        ? 'हैंड्स-फ्री मोड बंद कर दिया गया है।'
        : (langCode === 'te' ? 'హ్యాండ్స్-ఫ్రీ మోడ్ ఆపివేయబడింది.' : 'Hands-free mode has been turned off.');
      addBubble('assistant', byeMsg);
      await speak(byeMsg, langCode);
      setStatus('idle');
    }
  }

  async function handleResponse(data) {
    busy = false;

    if (data.message) {
      addBubble('assistant', data.message, data.sources);
      if (transcriptEl) {
        transcriptEl.textContent = data.message;
        transcriptEl.classList.remove('is-muted');
      }
    }

    renderOptions(data.options);
    showAction(data.action_url, data.action_label || (ui.open_page || 'Open page'));

    const payloadData = data.data || {};
    const requiresTwoStep = !!payloadData.requires_two_step;
    const otpSingleGroup = document.getElementById('otpSingleGroup');
    const otpTwoStepGroup = document.getElementById('otpTwoStepGroup');
    const otpInput1 = document.getElementById('otpInput1');
    const otpInput2 = document.getElementById('otpInput2');

    // Keep OTP codes completely hidden from the UI (delivered via Gmail)
    if (otpInput) {
      otpInput.type = 'password';
      otpInput.placeholder = '******';
    }
    if (otpInput1) {
      otpInput1.type = 'password';
      otpInput1.placeholder = '******';
    }
    if (otpInput2) {
      otpInput2.type = 'password';
      otpInput2.placeholder = '******';
    }
    if (otpError) {
      otpError.className = 'form-text text-muted';
      otpError.textContent = ui.otp_note || 'The assistant can prepare a transfer, but only this code can complete it.';
    }

    if (requiresTwoStep) {
      if (otpSingleGroup) otpSingleGroup.classList.add('d-none');
      if (otpTwoStepGroup) otpTwoStepGroup.classList.remove('d-none');
    } else {
      if (otpSingleGroup) otpSingleGroup.classList.remove('d-none');
      if (otpTwoStepGroup) otpTwoStepGroup.classList.add('d-none');
    }

    if (data.requires_otp) {
      if (successCard) successCard.classList.add('d-none');
      const heading = document.getElementById('otpHeading');
      const sub = document.getElementById('otpSub');
      const isDispute = payloadData.otp_kind === 'dispute';
      otpKind = isDispute ? 'dispute' : 'transfer';
      currentRequiresPin = !!(data && data.data && data.data.requires_pin) && !isDispute && !requiresTwoStep;
      if (heading) heading.textContent = isDispute
        ? (ui.confirm_dispute_heading || 'Confirm the dispute')
        : (currentRequiresPin ? 'Confirm with MPIN' : (requiresTwoStep ? 'Two-Step Verification' : (ui.confirm_heading || 'Confirm the transfer')));
      if (sub) sub.textContent = isDispute
        ? (ui.confirm_dispute_sub || 'Enter the six-digit code sent to your Gmail')
        : (currentRequiresPin ? 'Enter your 4–6 digit MPIN to confirm' : (requiresTwoStep ? 'Enter both codes sent to your Gmail for this high-value transfer' : (ui.confirm_sub || 'Enter the six-digit code sent to your Gmail')));
      if (otpInputLabel) {
        otpInputLabel.textContent = currentRequiresPin ? 'Enter your 4–6 digit MPIN' : (ui.otp_label || 'Enter 6-digit Gmail OTP');
      }
      if (otpBoxesWrap && otpInput) {
        if (!currentRequiresPin && !requiresTwoStep) {
          otpBoxesWrap.classList.remove('d-none');
          otpInput.classList.add('d-none');
          if (window.AURIS && window.AURIS.initOtpBoxes) window.AURIS.initOtpBoxes(otpBoxesWrap);
          if (otpBoxesWrap._aurisOtpReset) otpBoxesWrap._aurisOtpReset();
        } else {
          otpBoxesWrap.classList.add('d-none');
          otpInput.classList.remove('d-none');
          otpInput.placeholder = currentRequiresPin ? '••••' : '******';
        }
      }
      if (otpPanel) {
        otpPanel.classList.add('is-visible');
        syncOtpPlaceholder();
        otpPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        if (requiresTwoStep && otpInput1) otpInput1.focus();
        else if (!currentRequiresPin && otpBoxesWrap && otpBoxesWrap._aurisOtpFocus) otpBoxesWrap._aurisOtpFocus();
        else if (otpInput) otpInput.focus();
      }
    } else if (otpPanel && data.ok) {
      otpPanel.classList.remove('is-visible');
      syncOtpPlaceholder();
    }

    if (typeof data.speech === 'string' && data.speech) {
      setStatus('speaking');
      await speak(data.speech, data.lang);
    }

    setStatus('idle');

    // In 100% hands-free mode, re-arm listening automatically after spoken reply finishes!
    if (handsFreeActive) {
      scheduleHandsFreeListen(350);
    }
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken,
        'X-Requested-With': 'XMLHttpRequest',
      },
      credentials: 'same-origin',
      body: JSON.stringify(payload),
    });
    let data = {};
    try { data = await response.json(); } catch (error) { data = {}; }
    if (!response.ok && !data.message) {
      data.message = ui.unavailable || 'The assistant is temporarily unavailable. Please try again.';
    }
    return data;
  }

  async function sendCommand(text) {
    text = (text || '').trim();
    if (!text || busy) return;

    // Check for hands-free stop command
    const lower = text.toLowerCase();
    if (handsFreeActive && (
      lower === 'stop hands free' || lower === 'stop hands-free' ||
      lower === 'turn off hands free' || lower === 'turn off hands-free' ||
      lower === 'disable hands free' || lower === 'disable hands-free' ||
      lower === 'हैंड्स फ्री बंद करो' || lower === 'हैंड्स-फ्री बंद करो' ||
      lower === 'హ్యాండ్స్ ఫ్రీ ఆపు' || lower === 'హ్యాండ్స్-ఫ్రీ ఆపు'
    )) {
      await setHandsFree(false);
      return;
    }

    busy = true;
    clearOptions();
    showAction('');
    addBubble('user', text);
    if (input) input.value = '';
    if (transcriptEl) {
      transcriptEl.textContent = maskOtpInText(text);
      transcriptEl.classList.remove('is-muted');
    }
    setStatus('thinking');
    try {
      const data = await postJson(urls.command, { text, lang: langCode });
      await handleResponse(data);
    } catch (error) {
      busy = false;
      setStatus('error', ui.network_error || 'Network connection issue');
      window.setTimeout(() => setStatus('idle'), 2000);
      const message = ui.network_error || 'I could not reach the banking service. Please check your connection and try again.';
      addBubble('assistant', message);
      await speak(message);
      if (handsFreeActive) {
        scheduleHandsFreeListen(1200);
      }
    }
  }

  async function clarify(beneficiaryId) {
    busy = true;
    setStatus('thinking');
    try {
      const data = await postJson(urls.clarify, { beneficiary_id: beneficiaryId });
      await handleResponse(data);
    } catch (error) {
      busy = false;
      setStatus('idle');
    }
  }

  // ------------------------------------------------------------------
  // Speaking Language Switcher (Dynamic without full reload)
  // ------------------------------------------------------------------
  async function switchLanguage(newLang) {
    if (!newLang) return;
    langCode = newLang;
    bcp47 = BCP47[langCode] || 'en-IN';

    // Update STT mode: use browser recognizer with live typing if available; otherwise server Whisper
    useServerStt = !SpeechRecognition;
    if (recognition) {
      recognition.lang = bcp47;
    }
    recorder = null;

    if (stageLangSelect) stageLangSelect.value = langCode;
    if (topbarLangLabel) topbarLangLabel.textContent = bcp47;
    if (pageHeadLang) pageHeadLang.textContent = bcp47;
    langChips.forEach((chip) => {
      const active = chip.dataset.langChip === langCode;
      chip.classList.toggle('is-active', active);
      chip.setAttribute('aria-pressed', String(active));
    });

    // Update active class on topbar dropdown
    if (voiceLangMenu) {
      voiceLangMenu.querySelectorAll('.dropdown-item').forEach((item) => {
        item.classList.toggle('active', item.dataset.langCode === langCode);
      });
    }

    try {
      const data = await postJson(urls.language, { lang: langCode });
      if (data && data.ok) {
        if (data.status_labels) Object.assign(statusLabels, data.status_labels);
        if (data.ui_strings) Object.assign(ui, data.ui_strings);

        if (input) input.placeholder = ui.type_placeholder || 'Or type a command…';
        if (speakingLangText) speakingLangText.textContent = (ui.speaking_language || 'Speaking Language') + ':';
        if (handsFreeBannerText) handsFreeBannerText.textContent = ui.hands_free_banner || '100% Hands-Free Mode Active: Speak commands, amounts, and OTPs seamlessly without clicking.';
        updateHandsFreeUI();

        // Update suggestions
        if (chipsWrap && data.suggestions && data.suggestions.length) {
          chipsWrap.innerHTML = '';
          data.suggestions.forEach((suggestion) => {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'voice-chip';
            chip.dataset.voiceSuggestion = suggestion;
            chip.textContent = suggestion;
            chip.addEventListener('click', () => sendCommand(suggestion));
            chipsWrap.appendChild(chip);
          });
        }

        const switchMsg = ui.lang_changed ||
          (langCode === 'hi'
            ? 'भाषा बदलकर हिन्दी कर दी गई है। मैं आपकी क्या मदद कर सकता हूँ?'
            : (langCode === 'te'
              ? 'భాష తెలుగుకు మార్చబడింది. నేను మీకు ఎలా సహాయపడగలను?'
              : 'Language changed to English. How can I help you today?'));

        addBubble('assistant', switchMsg);
        if (transcriptEl) {
          transcriptEl.textContent = switchMsg;
          transcriptEl.classList.remove('is-muted');
        }
        await speak(switchMsg, langCode);
      }
    } catch (err) {
      console.warn('Language update request failed:', err);
    }

    setStatus('idle');
    if (handsFreeActive) {
      scheduleHandsFreeListen(350);
    }
  }

  // ------------------------------------------------------------------
  // Speech Recognition (Web Speech API) setup
  // ------------------------------------------------------------------
  if (SpeechRecognition) {
    try {
      recognition = new SpeechRecognition();
      recognition.lang = bcp47;
      recognition.interimResults = true;
      recognition.continuous = true; // Continuous listening for hands-free responsiveness!
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        listening = true;
        finalTranscript = '';
        if (window.SAISpeech && window.SAISpeech.playBeep) {
          window.SAISpeech.playBeep('start');
        }
        setStatus('listening');
        if (transcriptEl) {
          transcriptEl.textContent = listeningShort;
          transcriptEl.classList.add('is-muted');
        }
      };

      recognition.onresult = (event) => {
        let interim = '';
        for (let index = event.resultIndex; index < event.results.length; index += 1) {
          const result = event.results[index];
          if (result.isFinal) {
            finalTranscript += ' ' + result[0].transcript;
          } else {
            interim += result[0].transcript;
          }
        }
        const text = (finalTranscript + ' ' + interim).trim();
        rawSpeechText = text;
        if (transcriptEl && text) {
          transcriptEl.textContent = maskOtpInText(text);
          transcriptEl.classList.remove('is-muted');
        }
        if (input && text) {
          input.value = maskOtpInText(text);
        }

        // Auto-commit on natural pause (900ms silence after speaking)
        if (speechSilenceTimer) clearTimeout(speechSilenceTimer);
        if (text) {
          speechSilenceTimer = setTimeout(() => {
            speechSilenceTimer = null;
            if (listening && text) {
              const toSend = text;
              finalTranscript = '';
              listening = false;
              try { recognition.stop(); } catch (e) {}
              sendCommand(toSend);
            }
          }, 900);
        }
      };

      recognition.onerror = (event) => {
        if (speechSilenceTimer) {
          clearTimeout(speechSilenceTimer);
          speechSilenceTimer = null;
        }

        if (event.error === 'no-speech') {
          // Handled gracefully in hands-free mode
          if (handsFreeActive && !busy) {
            scheduleHandsFreeListen(400);
          }
          return;
        }

        if (event.error === 'not-allowed' || event.error === 'service-not-allowed' ||
            event.error === 'language-not-supported' || event.error === 'network' ||
            event.error === 'audio-capture') {
          // Seamlessly switch to server STT fallback (Whisper)
          useServerStt = true;
          if (handsFreeActive && !busy) {
            scheduleHandsFreeListen(300);
          } else if (listening) {
            startServerListening();
          }
          return;
        }

        listening = false;
        setStatus('idle');
      };

      recognition.onend = () => {
        listening = false;
        if (speechSilenceTimer) {
          clearTimeout(speechSilenceTimer);
          speechSilenceTimer = null;
        }
        if (finalTranscript.trim()) {
          const text = finalTranscript.trim();
          finalTranscript = '';
          sendCommand(text);
        } else {
          setStatus('idle');
          if (langCode === 'te' && !finalTranscript.trim()) {
            // If browser recognition silently produced no Telugu, smoothly switch to server Whisper
            useServerStt = true;
            if (handsFreeActive && !busy) {
              scheduleHandsFreeListen(400);
            }
          } else if (handsFreeActive && !busy) {
            scheduleHandsFreeListen(400);
          }
        }
      };
    } catch (e) {
      recognition = null;
      useServerStt = true;
    }
  } else {
    useServerStt = true;
  }

  function startServerListening() {
    if (!window.SAISpeech || !urls.transcribe) {
      showWarning('Speech recognition service is temporarily unavailable.');
      return;
    }
    if (window.SAISpeech.playBeep) window.SAISpeech.playBeep('start');
    if (!recorder) {
      recorder = window.SAISpeech.createServerRecorder({
        lang: bcp47,
        langCode,
        url: urls.transcribe,
        strings: ui,
        onStatus: (state) => {
          if (state === 'recording') {
            listening = true;
            setStatus('listening', ui.recording || statusLabels.listening);
            if (transcriptEl) {
              transcriptEl.textContent = listeningShort;
              transcriptEl.classList.add('is-muted');
            }
          } else if (state === 'processing_audio') {
            listening = false;
            setStatus('thinking', ui.processing_audio || statusLabels.thinking);
          }
        },
        onText: async (text) => {
          listening = false;
          setStatus('idle');
          if (transcriptEl && text) {
            transcriptEl.textContent = text;
            transcriptEl.classList.remove('is-muted');
          }
          if (input && text) {
            input.value = text;
          }
          await sendCommand(text);
        },
        onError: (message) => {
          listening = false;
          setStatus('idle');
          if (handsFreeActive && !busy) {
            scheduleHandsFreeListen(1200);
          }
        },
      });
    }
    recorder.start();
  }

  function startListening() {
    if (busy) {
      setStatus('thinking');
      return;
    }
    if (window.SAISpeech) window.SAISpeech.stopAudio();

    if (useServerStt || !recognition) {
      if (recorder && recorder.isRecording()) recorder.stop();
      else startServerListening();
      return;
    }

    if (listening) {
      try { recognition.stop(); } catch (e) { /* ignore */ }
      return;
    }

    try {
      recognition.lang = bcp47;
      recognition.start();
    } catch (error) {
      // If recognition.start() throws (e.g. already started or blocked), smoothly fall back to server STT
      console.warn('Recognition start failed, falling back to server STT:', error);
      startServerListening();
    }
  }

  function stopListening() {
    listening = false;
    if (speechSilenceTimer) {
      clearTimeout(speechSilenceTimer);
      speechSilenceTimer = null;
    }
    if (recorder && recorder.isRecording()) {
      recorder.stop();
    }
    if (recognition) {
      try { recognition.stop(); } catch (e) { /* ignore */ }
    }
    if (window.SAISpeech && window.SAISpeech.playBeep) {
      window.SAISpeech.playBeep('stop');
    }
  }

  if (orb) {
    orb.addEventListener('click', () => {
      if (listening) stopListening();
      else startListening();
    });
  }

  // ------------------------------------------------------------------
  // Text fallback / quick chips
  // ------------------------------------------------------------------
  if (form) {
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const val = input ? input.value : '';
      const toSend = (rawSpeechText && val === maskOtpInText(rawSpeechText)) ? rawSpeechText : val;
      rawSpeechText = '';
      sendCommand(toSend);
    });
  }

  document.querySelectorAll('[data-voice-suggestion]').forEach((chip) => {
    chip.addEventListener('click', () => sendCommand(chip.dataset.voiceSuggestion));
  });

  if (speakToggle) {
    const onLabel = `<i class="bi bi-volume-up"></i> ${ui.speak_on || 'Voice replies on'}`;
    const offLabel = `<i class="bi bi-volume-mute"></i> ${ui.speak_off || 'Voice replies off'}`;
    speakToggle.innerHTML = onLabel;
    speakToggle.addEventListener('click', () => {
      speakReplies = !speakReplies;
      speakToggle.innerHTML = speakReplies ? onLabel : offLabel;
      if (!speakReplies && window.SAISpeech) window.SAISpeech.stopAudio();
    });
  }

  // Speaking Language dropdown + native-script chips on stage
  if (stageLangSelect) {
    stageLangSelect.addEventListener('change', (e) => {
      switchLanguage(e.target.value);
    });
  }
  langChips.forEach((chip) => {
    chip.addEventListener('click', () => {
      switchLanguage(chip.dataset.langChip);
    });
  });

  // Topbar language dropdown links
  if (voiceLangMenu) {
    voiceLangMenu.querySelectorAll('.dropdown-item').forEach((item) => {
      item.addEventListener('click', (e) => {
        const targetLang = item.dataset.langCode;
        if (targetLang) {
          e.preventDefault();
          switchLanguage(targetLang);
        }
      });
    });
  }

  // Hands-free toggle button
  if (handsFreeToggle) {
    handsFreeToggle.addEventListener('click', () => {
      setHandsFree(!handsFreeActive);
    });
  }

  // OTP confirmation
  if (otpForm) {
    otpForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const otpSingleGroup = document.getElementById('otpSingleGroup');
      const isTwoStep = otpSingleGroup && otpSingleGroup.classList.contains('d-none');
      const oInput1 = document.getElementById('otpInput1');
      const oInput2 = document.getElementById('otpInput2');

      let payload = {};
      if (isTwoStep) {
        const o1 = ((oInput1 && oInput1.value) || '').trim();
        const o2 = ((oInput2 && oInput2.value) || '').trim();
        if (!/^\d{6}$/.test(o1) || !/^\d{6}$/.test(o2)) {
          otpError.className = 'form-text text-danger';
          otpError.textContent = 'Please enter both six digit verification codes (OTP 1 and OTP 2).';
          return;
        }
        payload = { otp: o1, otp2: o2 };
      } else {
        const otp = ((otpInput && otpInput.value) || '').trim();
        const pattern = currentRequiresPin ? /^\d{4,6}$/ : /^\d{6}$/;
        if (!pattern.test(otp)) {
          otpError.className = 'form-text text-danger';
          otpError.textContent = currentRequiresPin ? 'Enter your 4–6 digit MPIN.' : 'Enter the six-digit code.';
          setStatus('error', currentRequiresPin ? 'Invalid MPIN format' : 'Invalid OTP format');
          window.setTimeout(() => setStatus('idle'), 1400);
          return;
        }
        payload = { otp };
      }

      busy = true;
      setStatus('thinking');
      if (otpError) otpError.textContent = '';
      const target = otpKind === 'dispute' ? urls.disputeConfirm : urls.confirm;
      try {
        const data = await postJson(target, payload);
        if (data.ok) {
          if (otpInput) otpInput.value = '';
          if (otpBoxesWrap && otpBoxesWrap._aurisOtpReset) otpBoxesWrap._aurisOtpReset();
          if (oInput1) oInput1.value = '';
          if (oInput2) oInput2.value = '';
          if (otpPanel) otpPanel.classList.remove('is-visible');
          if (successCard) {
            if (successText && data.message) successText.textContent = maskOtpInText(data.message);
            successCard.classList.remove('d-none');
            window.setTimeout(() => {
              successCard.classList.add('d-none');
              syncOtpPlaceholder();
            }, 6000);
          }
          syncOtpPlaceholder();
        } else {
          setStatus('error', 'Verification failed');
          window.setTimeout(() => setStatus('idle'), 1600);
        }
        await handleResponse(data);
      } catch (error) {
        busy = false;
        setStatus('error', 'Network error');
        window.setTimeout(() => setStatus('idle'), 1600);
        if (otpError) {
          otpError.className = 'form-text text-danger';
          otpError.textContent = 'Verification could not be completed. Please try again.';
        }
      }
    });
  }

  if (otpInput) {
    otpInput.addEventListener('input', () => {
      otpInput.value = otpInput.value.replace(/\D/g, '').slice(0, 6);
    });
  }
  const oInput1 = document.getElementById('otpInput1');
  const oInput2 = document.getElementById('otpInput2');
  if (oInput1) {
    oInput1.addEventListener('input', () => {
      oInput1.value = oInput1.value.replace(/\D/g, '').slice(0, 6);
    });
  }
  if (oInput2) {
    oInput2.addEventListener('input', () => {
      oInput2.value = oInput2.value.replace(/\D/g, '').slice(0, 6);
    });
  }

  // Initial state setup
  if (otpInput) {
    otpInput.type = 'password';
    otpInput.placeholder = '******';
  }
  if (oInput1) {
    oInput1.type = 'password';
    oInput1.placeholder = '******';
  }
  if (oInput2) {
    oInput2.type = 'password';
    oInput2.placeholder = '******';
  }
  updateHandsFreeUI();
  setStatus('idle');
  // If user previously left hands-free active, activate after first interaction or 1s
  if (handsFreeActive) {
    scheduleHandsFreeListen(1000);
  }
})();
