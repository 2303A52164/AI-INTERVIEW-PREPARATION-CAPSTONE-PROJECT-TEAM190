/* ==========================================================================
   AI INTERVIEW PRO - INTERVIEW SIMULATOR & TALKING AI AVATAR ENGINE
   ========================================================================== */

class InterviewSimulator {
  constructor() {
    this.sessionConfig = {
      role: 'software_engineer',
      roleName: 'Software Engineer',
      jdText: '',
      resumeText: '',
      difficulty: 'Mid-Level',
      categories: ['technical', 'aptitude', 'hr'],
      questionCount: 3
    };

    this.activeQuestions = [];
    this.currentIndex = 0;
    this.answers = [];
    this.timerInterval = null;
    this.secondsElapsed = 0;
    this.isPaused = false;
    this.isSpeaking = false;
    this.isListening = false;
    this.speechRecognition = null;
    this.mouthInterval = null;
    this.speakTimeout = null;
    this.preDictationText = '';
    this.voiceEnabled = this.loadVoiceEnabled();
  }

  // Persisted AI Voice Narration preference (shared between Setup page & in-session toggle)
  loadVoiceEnabled() {
    const saved = localStorage.getItem('ai_interview_voice_enabled');
    return saved === null ? true : saved === 'true';
  }

  setVoiceEnabled(enabled) {
    this.voiceEnabled = enabled;
    localStorage.setItem('ai_interview_voice_enabled', String(enabled));

    // Keep both toggle switches (Setup page + in-session top bar) in sync
    const setupToggle = document.getElementById('setup-voice-toggle');
    const simToggle = document.getElementById('sim-voice-toggle');
    if (setupToggle) setupToggle.checked = enabled;
    if (simToggle) simToggle.checked = enabled;

    // Update status badge pill
    const statusPill = document.getElementById('setup-voice-status-text');
    if (statusPill) {
      statusPill.textContent = enabled ? 'ON' : 'OFF';
      statusPill.className = `voice-status-pill ${enabled ? 'on' : 'off'}`;
    }

    // If voice is turned off mid-speech, stop immediately
    if (!enabled && this.isSpeaking) {
      window.speechSynthesis.cancel();
      this.setSpeakingState(false);
    }

    const speakBtn = document.getElementById('btn-speak-question');
    const statusText = document.getElementById('ai-avatar-status-text');
    if (speakBtn) {
      speakBtn.disabled = !enabled;
      speakBtn.title = enabled ? 'Repeat the question aloud' : 'Turn on AI Voice to use this';
    }
    if (statusText && !this.isSpeaking) {
      statusText.textContent = enabled ? 'AI Interviewer: Ready • Timer active' : 'AI Interviewer: Voice narration is off';
    }
  }

  // Start new mock session immediately
  startSession(config) {
    this.sessionConfig = { ...this.sessionConfig, ...config };

    showToast('Starting mock interview session...', 'info');

    // Cancel any previous speech or timers
    if (this.speakTimeout) {
      clearTimeout(this.speakTimeout);
      this.speakTimeout = null;
    }
    window.speechSynthesis.cancel();
    this.setSpeakingState(false);

    // Generate tailored, unrepeated questions immediately from resume & role
    const pastQuestions = llmService.loadAskedSignatures();
    this.activeQuestions = llmService.generateSynthesizedQuestions(this.sessionConfig, pastQuestions);

    if (!this.activeQuestions || this.activeQuestions.length === 0) {
      this.activeQuestions = getQuestionsForSession(
        this.sessionConfig.role,
        this.sessionConfig.categories,
        this.sessionConfig.questionCount
      );
    }

    // Record signatures to guarantee non-repetition across sessions
    this.activeQuestions.forEach(q => llmService.recordAskedSignature(q.question));

    this.currentIndex = 0;
    this.answers = this.activeQuestions.map(q => ({
      questionId: q.id,
      questionText: q.question,
      category: q.category,
      difficulty: q.difficulty || this.sessionConfig.difficulty,
      keywords: q.keywords || ['architecture', 'trade-offs'],
      idealAnswer: q.idealAnswer,
      contextTip: q.contextTip,
      candidateAnswer: '',
      timeSpentSeconds: 0
    }));

    this.secondsElapsed = 0;
    this.isPaused = false;
    this.startTimer();
    this.renderCurrentQuestion();

    // Automatically speak the first question aloud via talking AI avatar if voice enabled
    if (this.voiceEnabled) {
      if (this.speakTimeout) clearTimeout(this.speakTimeout);
      this.speakTimeout = setTimeout(() => {
        this.readQuestionAloud();
      }, 400);
    }

    return true;
  }

  // Timer controls
  startTimer() {
    this.stopTimer();
    this.timerInterval = setInterval(() => {
      if (!this.isPaused) {
        this.secondsElapsed++;
        if (this.answers[this.currentIndex]) {
          this.answers[this.currentIndex].timeSpentSeconds++;
        }
        this.updateTimerDisplay();
      }
    }, 1000);
  }

  stopTimer() {
    if (this.timerInterval) {
      clearInterval(this.timerInterval);
      this.timerInterval = null;
    }
  }

  togglePause() {
    this.isPaused = !this.isPaused;
    const pauseBtn = document.getElementById('btn-timer-pause');
    if (pauseBtn) {
      pauseBtn.innerHTML = this.isPaused
        ? `<svg width="14" height="14" fill="currentColor" viewBox="0 0 16 16"><path d="m11.596 8.697-6.363 3.692c-.54.313-1.233-.066-1.233-.697V4.308c0-.63.692-1.01 1.233-.696l6.363 3.692a.802.802 0 0 1 0 1.393z"/></svg> Resume`
        : `<svg width="14" height="14" fill="currentColor" viewBox="0 0 16 16"><path d="M5.5 3.5A1.5 1.5 0 0 1 7 5v6a1.5 1.5 0 0 1-3 0V5a1.5 1.5 0 0 1 1.5-1.5zm5 0A1.5 1.5 0 0 1 12 5v6a1.5 1.5 0 0 1-3 0V5a1.5 1.5 0 0 1 1.5-1.5z"/></svg> Pause`;
    }
  }

  updateTimerDisplay() {
    const timerEl = document.getElementById('interview-clock-display');
    if (!timerEl) return;
    const mins = Math.floor(this.secondsElapsed / 60).toString().padStart(2, '0');
    const secs = (this.secondsElapsed % 60).toString().padStart(2, '0');
    timerEl.textContent = `${mins}:${secs}`;
  }

  // Render active question in simulator
  renderCurrentQuestion() {
    const q = this.activeQuestions[this.currentIndex];
    if (!q) return;

    // Category Badge
    const categoryBadgeEl = document.getElementById('sim-question-category');
    if (categoryBadgeEl) {
      categoryBadgeEl.className = 'badge';
      if (q.category === 'technical') {
        categoryBadgeEl.classList.add('badge-tech');
        categoryBadgeEl.textContent = `Technical • ${q.difficulty || this.sessionConfig.difficulty}`;
      } else if (q.category === 'aptitude') {
        categoryBadgeEl.classList.add('badge-apt');
        categoryBadgeEl.textContent = `Analytical / Aptitude`;
      } else {
        categoryBadgeEl.classList.add('badge-hr');
        categoryBadgeEl.textContent = `HR & Behavioral`;
      }
    }

    // Counter & Progress Bar
    const counterEl = document.getElementById('sim-question-counter');
    if (counterEl) {
      counterEl.textContent = `Question ${this.currentIndex + 1} of ${this.activeQuestions.length}`;
    }

    const progressPercent = ((this.currentIndex + 1) / this.activeQuestions.length) * 100;
    const progressBarFill = document.getElementById('sim-progress-bar-fill');
    if (progressBarFill) {
      progressBarFill.style.width = `${progressPercent}%`;
    }

    // Question Text & Tip
    const questionTextEl = document.getElementById('sim-question-text');
    if (questionTextEl) {
      questionTextEl.textContent = q.question;
    }

    const tipEl = document.getElementById('sim-question-tip');
    if (tipEl) {
      tipEl.textContent = q.contextTip || 'Focus on structured problem solving, specific technical decisions, and measurable outcomes.';
    }

    // Textarea Answer
    const textarea = document.getElementById('sim-answer-textarea');
    if (textarea) {
      textarea.value = this.answers[this.currentIndex].candidateAnswer || '';
      this.updateWordCount(textarea.value);
    }

    // Update Action Button
    const submitBtn = document.getElementById('sim-btn-submit-next');
    if (submitBtn) {
      const isLast = this.currentIndex === this.activeQuestions.length - 1;
      submitBtn.innerHTML = isLast
        ? `Submit & Complete Interview <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M12.736 3.97a.733.733 0 0 1 1.047 0c.286.289.29.756.01 1.05L7.88 12.01a.733.733 0 0 1-1.065.02L3.217 8.384a.757.757 0 0 1 0-1.06.733.733 0 0 1 1.047 0l3.052 3.093 5.4-6.425z"/></svg>`
        : `Next Question <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path fill-rule="evenodd" d="M4 8a.5.5 0 0 1 .5-.5h5.793L8.146 5.354a.5.5 0 1 1 .708-.708l3 3a.5.5 0 0 1 0 .708l-3 3a.5.5 0 0 1-.708-.708L10.293 8.5H4.5A.5.5 0 0 1 4 8"/></svg>`;
    }

    this.setIdleState();
    this.setVoiceEnabled(this.voiceEnabled); // sync toggle UI + speak button disabled state
  }

  // Update Answer word/char count
  updateWordCount(text) {
    const trimmed = text.trim();
    const wordCount = trimmed ? trimmed.split(/\s+/).length : 0;
    const charCount = text.length;

    const countEl = document.getElementById('sim-word-count');
    if (countEl) {
      countEl.textContent = `${wordCount} words | ${charCount} characters`;
    }

    if (this.answers[this.currentIndex]) {
      this.answers[this.currentIndex].candidateAnswer = text;
    }

    this.updateTrainerLiveNote(wordCount);
  }

  // AI Trainer: live coaching note that reacts to how much the candidate has written
  updateTrainerLiveNote(wordCount) {
    const noteEl = document.getElementById('ai-trainer-live-note');
    if (!noteEl) return;

    if (wordCount === 0) {
      noteEl.innerHTML = '💡 Use the <strong>STAR method</strong> — Situation, Task, Action, Result — to keep your answer structured.';
    } else if (wordCount < 25) {
      noteEl.innerHTML = '✍️ Good start — try adding more specific detail: what exactly did <em>you</em> do, and what was the outcome?';
    } else if (wordCount < 90) {
      noteEl.innerHTML = '👍 Solid length. Make sure you clearly state the <strong>Result</strong> — a metric, outcome, or lesson learned.';
    } else {
      noteEl.innerHTML = '🎯 Great depth! Read it back once — trim anything that doesn\'t directly support your main point.';
    }
  }

  // Next Question
  proceedNextQuestion() {
    const currentAns = document.getElementById('sim-answer-textarea')?.value.trim() || '';
    this.answers[this.currentIndex].candidateAnswer = currentAns;

    if (this.isSpeaking) {
      window.speechSynthesis.cancel();
      this.setSpeakingState(false);
    }

    if (this.currentIndex < this.activeQuestions.length - 1) {
      this.currentIndex++;
      this.renderCurrentQuestion();
      showToast(`Question ${this.currentIndex + 1} of ${this.activeQuestions.length}`, 'info');

      // Auto-speak next question if voice enabled
      if (this.voiceEnabled) {
        if (this.speakTimeout) clearTimeout(this.speakTimeout);
        this.speakTimeout = setTimeout(() => {
          this.readQuestionAloud();
        }, 350);
      }
    } else {
      this.finishSession();
    }
  }

  // Skip Question
  skipQuestion() {
    if (this.speakTimeout) {
      clearTimeout(this.speakTimeout);
      this.speakTimeout = null;
    }
    window.speechSynthesis.cancel();
    this.setSpeakingState(false);

    if (this.answers[this.currentIndex]) {
      this.answers[this.currentIndex].candidateAnswer = '[Question Skipped by Candidate]';
    }

    if (this.currentIndex < this.activeQuestions.length - 1) {
      this.currentIndex++;
      this.renderCurrentQuestion();
      showToast('Question skipped.', 'info');
    } else {
      this.finishSession();
    }
  }

  // Complete Interview & Run AI Scoring
  async finishSession() {
    this.stopTimer();

    if (this.speakTimeout) {
      clearTimeout(this.speakTimeout);
      this.speakTimeout = null;
    }
    window.speechSynthesis.cancel();
    this.setSpeakingState(false);

    if (this.isListening && this.speechRecognition) {
      try { this.speechRecognition.stop(); } catch (e) {}
      this.setListeningState(false);
    }

    showToast('AI is analyzing your answers & preparing detailed feedback...', 'info');

    // Local baseline (always available, ensures scorecard never fails)
    const evaluation = this.evaluateResponses();

    // Call AI evaluation via Backend API (OpenRouter GLM-5.3 Flash)
    try {
      const aiResult = await llmService.evaluateInterviewWithAI(this.sessionConfig, this.answers);
      if (aiResult) {
        this.mergeAIEvaluation(evaluation, aiResult);
        showToast('Interview evaluated by GLM-5.3 Flash! Detailed personalized scorecard ready.', 'success');
      } else {
        showToast('Interview complete! Detailed scorecard and recommendations ready.', 'success');
      }
    } catch (err) {
      console.warn('AI evaluation failed, using built-in scoring engine:', err);
      showToast('Interview complete! Detailed scorecard ready.', 'success');
    }

    const savedRecord = appState.recordInterview(evaluation);

    // Best-effort: persist this interview into SQLite database
    syncInterviewToBackend(this.sessionConfig, this.answers, evaluation);

    renderFeedbackScreen(savedRecord);
    router.navigateTo('feedback');
  }

  // Overlay the AI's scores, ratings and personalized insights onto the local evaluation
  mergeAIEvaluation(evaluation, aiResult) {
    if (typeof aiResult.overallScore === 'number') evaluation.overallScore = Math.round(aiResult.overallScore);
    if (aiResult.rating) evaluation.rating = aiResult.rating;
    if (aiResult.executiveSummary) evaluation.executiveSummary = aiResult.executiveSummary;

    evaluation.metrics = {
      technical: typeof aiResult.technicalScore === 'number' ? Math.round(aiResult.technicalScore) : evaluation.metrics.technical,
      aptitude: typeof aiResult.aptitudeScore === 'number' ? Math.round(aiResult.aptitudeScore) : evaluation.metrics.aptitude,
      communication: typeof aiResult.communicationScore === 'number' ? Math.round(aiResult.communicationScore) : evaluation.metrics.communication
    };

    if (Array.isArray(aiResult.strengths) && aiResult.strengths.length > 0) {
      evaluation.insights.strengths = aiResult.strengths;
    }
    if (Array.isArray(aiResult.improvements) && aiResult.improvements.length > 0) {
      evaluation.insights.improvements = aiResult.improvements;
    }

    if (Array.isArray(aiResult.perQuestionFeedback)) {
      aiResult.perQuestionFeedback.forEach(item => {
        const target = evaluation.breakdown[item.index];
        if (target) {
          if (typeof item.score === 'number') target.score = Math.round(item.score);
          if (item.feedback) target.feedback = item.feedback;
          if (item.howToImprove) target.howToImprove = item.howToImprove;
          if (Array.isArray(item.keyOmissions)) target.keyOmissions = item.keyOmissions;
          if (item.idealAnswer) target.idealAnswer = item.idealAnswer;
        }
      });
    }
  }

  // AI Evaluation Scoring Algorithm
  evaluateResponses() {
    let totalKeywordHits = 0;
    let totalKeywordsPossible = 0;
    let totalWords = 0;

    const answeredList = this.answers.filter(ans => {
      const text = (ans.candidateAnswer || '').trim();
      return text.length > 0 && !text.toLowerCase().includes('[question skipped') && text !== 'No response provided.';
    });

    const breakdown = this.answers.map((ans, idx) => {
      const rawText = (ans.candidateAnswer || '').trim();
      const isSkipped = !rawText || rawText.toLowerCase().includes('[question skipped') || rawText === 'No response provided.';
      const text = isSkipped ? '' : rawText.toLowerCase();

      let matchedKeywords = [];
      let missingKeywords = [];

      if (!isSkipped) {
        (ans.keywords || []).forEach(kw => {
          totalKeywordsPossible++;
          if (text.includes(kw.toLowerCase())) {
            matchedKeywords.push(kw);
            totalKeywordHits++;
          } else {
            missingKeywords.push(kw);
          }
        });
        totalWords += text.split(/\s+/).length;
      } else {
        totalKeywordsPossible += (ans.keywords || []).length;
        missingKeywords = [...(ans.keywords || [])];
      }

      const qWords = isSkipped ? 0 : text.split(/\s+/).length;
      const topic = (ans.questionText || `Question ${idx + 1}`).split('?')[0].split('.')[0].slice(0, 50).trim();

      let qScore = 0;
      let feedback = '';
      let howToImprove = '';

      if (isSkipped || qWords === 0) {
        qScore = 0;
        feedback = `No answer was submitted for this ${ans.category || 'interview'} question on '${topic}'. Zero credit awarded.`;
        howToImprove = `To answer this question in an interview: 1. State your architectural assumptions. 2. Address core concepts: ${(ans.keywords || []).slice(0, 3).join(', ') || 'fundamental principles'}. 3. Discuss failure mitigation and trade-offs.`;
      } else if (qWords < 20) {
        qScore = Math.min(50, 20 + matchedKeywords.length * 8);
        feedback = `Your answer on '${topic}' was very brief (${qWords} words). While you touched on ${matchedKeywords.join(', ') || 'initial concepts'}, it lacked the technical depth and edge-case analysis expected at ${this.sessionConfig.difficulty} level.`;
        howToImprove = `Expand this answer by: 1. Detailing ${missingKeywords.slice(0, 2).join(', ') || 'trade-offs and concurrency'}. 2. Quantifying outcomes with measurable metrics. 3. Explaining error recovery.`;
      } else if (matchedKeywords.length >= Math.max(1, Math.floor((ans.keywords?.length || 1) * 0.5)) && qWords >= 25) {
        qScore = Math.min(96, 70 + matchedKeywords.length * 6);
        feedback = `Strong response on '${topic}'! You effectively addressed core principles, incorporating key concepts like ${matchedKeywords.slice(0, 3).join(', ')}.`;
        howToImprove = `To achieve a perfect score: detail production edge cases such as ${missingKeywords[0] || 'sudden traffic spikes'} and discuss telemetry and observability.`;
      } else {
        qScore = Math.min(80, 50 + matchedKeywords.length * 6 + Math.min(15, Math.floor(qWords / 4)));
        feedback = `Solid foundation on '${topic}' (${qWords} words). You explained the general approach but omitted deeper analysis of ${missingKeywords.slice(0, 2).join(', ') || 'system constraints'}.`;
        howToImprove = `Improve this response by: 1. Explicitly comparing alternatives (latency vs consistency). 2. Citing concrete industry tools for ${missingKeywords.slice(0, 2).join(', ') || 'scalability'}.`;
      }

      return {
        questionId: ans.questionId,
        questionText: ans.questionText,
        category: ans.category,
        difficulty: ans.difficulty,
        candidateAnswer: isSkipped ? 'No response provided.' : rawText,
        score: qScore,
        matchedKeywords: isSkipped ? [] : matchedKeywords,
        missingKeywords,
        keyOmissions: missingKeywords.slice(0, 3),
        feedback,
        howToImprove,
        idealAnswer: ans.idealAnswer || `A top-performing response should clearly structure the solution, detail trade-offs, and cover error recovery.`
      };
    });

    const totalQuestions = this.answers.length;
    const answeredCount = answeredList.length;

    // CASE 1: ZERO QUESTIONS ANSWERED
    if (answeredCount === 0) {
      return {
        role: this.sessionConfig.role,
        roleName: this.sessionConfig.roleName,
        difficulty: this.sessionConfig.difficulty,
        categories: this.sessionConfig.categories,
        questions: this.activeQuestions,
        overallScore: 0,
        rating: 'Incomplete - No Answers Provided',
        metrics: { technical: 0, aptitude: 0, communication: 0 },
        executiveSummary: `No responses were submitted for this ${this.sessionConfig.roleName} (${this.sessionConfig.difficulty}) interview session (0 of ${totalQuestions} questions answered). Scoring requires candidate answers. Please retry and provide spoken or typed answers to receive a full AI evaluation.`,
        insights: {
          strengths: ['No answers submitted — complete questions in your next session to receive performance strengths.'],
          improvements: [
            {
              area: 'Complete Interview Participation',
              whatWasMissing: 'All questions were left blank without an answer.',
              howToImprove: 'In live interviews, leaving prompts blank results in an automatic zero. Always attempt a response by structuring your thoughts, asking clarifying questions, or breaking down the problem.'
            }
          ]
        },
        breakdown
      };
    }

    // CASE 2: AT LEAST ONE QUESTION ANSWERED
    const techQuestions = breakdown.filter(b => (b.category || '').toLowerCase().includes('tech'));
    const aptQuestions = breakdown.filter(b => (b.category || '').toLowerCase().includes('apt') || (b.category || '').toLowerCase().includes('logic'));
    const hrQuestions = breakdown.filter(b => (b.category || '').toLowerCase().includes('hr') || (b.category || '').toLowerCase().includes('behav'));

    const avgScore = (arr) => arr.length ? Math.round(arr.reduce((a, c) => a + c.score, 0) / arr.length) : 0;

    const technicalScore = avgScore(techQuestions);
    const aptitudeScore = avgScore(aptQuestions);
    const hrScore = avgScore(hrQuestions);

    const overallScore = Math.round(breakdown.reduce((sum, b) => sum + b.score, 0) / totalQuestions);

    let rating = 'Needs Practice';
    if (overallScore >= 85) rating = 'Strong Hire (Top 5%)';
    else if (overallScore >= 70) rating = 'Hire / Qualified';
    else if (overallScore >= 50) rating = 'Lean Hire';

    const strengths = [];
    breakdown.forEach(b => {
      if (b.score >= 65 && b.candidateAnswer !== 'No response provided.') {
        const t = b.questionText.split('?')[0].split('.')[0].slice(0, 45).trim();
        strengths.push(`Demonstrated solid ${b.category} grasp on '${t}': effectively incorporated ${b.matchedKeywords.slice(0, 2).join(', ') || 'structured logic'}.`);
      }
    });

    if (strengths.length === 0) {
      strengths.push(`Attempted ${answeredCount} of ${totalQuestions} questions for ${this.sessionConfig.roleName} (${this.sessionConfig.difficulty}).`);
    }

    const improvements = [];
    const skippedItems = breakdown.filter(b => b.score === 0 || b.candidateAnswer === 'No response provided.');
    if (skippedItems.length > 0) {
      const skippedTopics = skippedItems.slice(0, 2).map(s => `'${s.questionText.split('?')[0].slice(0, 35)}'`).join(', ');
      improvements.push({
        area: 'Unanswered & Skipped Prompts',
        whatWasMissing: `${skippedItems.length} question(s) were left blank (${skippedTopics}), receiving zero marks.`,
        howToImprove: 'Always attempt every prompt. In engineering interviews, walking through a structured hypothesis or clarifying questions demonstrates problem-solving ability and earns partial credit.'
      });
    }

    breakdown.forEach(b => {
      if (b.score > 0 && b.score < 80 && improvements.length < 3) {
        const t = b.questionText.split('?')[0].split('.')[0].slice(0, 40).trim();
        improvements.push({
          area: `${b.category} Focus: ${t}`,
          whatWasMissing: `Answer lacked depth on specific edge cases and trade-offs (${b.missingKeywords.slice(0, 2).join(', ') || 'constraints'}).`,
          howToImprove: b.howToImprove
        });
      }
    });

    if (improvements.length === 0) {
      improvements.push({
        area: `${this.sessionConfig.roleName} Scalability & Edge Cases`,
        whatWasMissing: 'Continue deepening trade-offs between consistency, latency, and observability.',
        howToImprove: 'In future interviews, explicitly discuss distributed tracing, circuit breakers, and canary rollout strategies.'
      });
    }

    const execSummary = `Candidate attempted ${answeredCount} of ${totalQuestions} questions for ${this.sessionConfig.roleName} (${this.sessionConfig.difficulty}), earning an overall score of ${overallScore}/100 (${rating}). ` +
      (skippedItems.length > 0 ? `${skippedItems.length} question(s) were left unanswered. ` : 'All questions were attempted. ') +
      `Primary focus: ${improvements[0].area}.`;

    return {
      role: this.sessionConfig.role,
      roleName: this.sessionConfig.roleName,
      difficulty: this.sessionConfig.difficulty,
      categories: this.sessionConfig.categories,
      questions: this.activeQuestions,
      overallScore,
      rating,
      metrics: {
        technical: technicalScore,
        aptitude: aptitudeScore,
        communication: hrScore
      },
      executiveSummary: execSummary,
      insights: {
        strengths: strengths.slice(0, 3),
        improvements: improvements.slice(0, 3)
      },
      breakdown
    };
  }
      metrics: {
        technical: technicalScore,
        aptitude: aptitudeScore,
        communication: hrScore
      },
      insights: {
        strengths,
        improvements
      },
      breakdown
    };
  }

  // ==========================================================================
  // TALKING AI AVATAR & SPEECH SYNTHESIS CONTROLS
  // ==========================================================================
  readQuestionAloud() {
    if (!('speechSynthesis' in window)) {
      showToast('Text-to-speech is not supported in this browser.', 'info');
      return;
    }

    // Cancel any queued speech timer
    if (this.speakTimeout) {
      clearTimeout(this.speakTimeout);
      this.speakTimeout = null;
    }

    // If microphone is active, pause it so it doesn't pick up and repeat the AI's question
    if (this.isListening && this.speechRecognition) {
      try { this.speechRecognition.stop(); } catch (e) {}
      this.setListeningState(false);
    }

    // If user clicked while actively speaking, stop immediately
    if (this.isSpeaking) {
      window.speechSynthesis.cancel();
      this.setSpeakingState(false);
      return;
    }

    // Ensure audio channel is completely flushed before starting
    window.speechSynthesis.cancel();

    if (!this.voiceEnabled) {
      const statusText = document.getElementById('ai-avatar-status-text');
      if (statusText) statusText.textContent = 'AI Interviewer: Voice narration is off';
      return;
    }

    const q = this.activeQuestions[this.currentIndex];
    if (!q || !q.question) return;

    // Small delay prevents browser speech engine buffer race conditions
    this.speakTimeout = setTimeout(() => {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(q.question);
      utterance.rate = 1.0;
      utterance.pitch = 1.0;

      utterance.onstart = () => this.setSpeakingState(true);
      utterance.onend = () => this.setSpeakingState(false);
      utterance.onerror = () => this.setSpeakingState(false);

      window.speechSynthesis.speak(utterance);
    }, 60);
  }

  setSpeakingState(speaking) {
    this.isSpeaking = speaking;
    const stage = document.getElementById('talking-ai-stage');
    const avatarWrap = document.getElementById('ai-face-hologram');
    const speakBtn = document.getElementById('btn-speak-question');
    const statusText = document.getElementById('ai-avatar-status-text');

    if (speaking) {
      if (stage) stage.classList.add('speaking');
      if (avatarWrap) avatarWrap.classList.add('speaking');
      if (speakBtn) speakBtn.innerHTML = `<svg width="14" height="14" fill="currentColor" viewBox="0 0 16 16"><path d="M5.5 3.5A1.5 1.5 0 0 1 7 5v6a1.5 1.5 0 0 1-3 0V5a1.5 1.5 0 0 1 1.5-1.5zm5 0A1.5 1.5 0 0 1 12 5v6a1.5 1.5 0 0 1-3 0V5a1.5 1.5 0 0 1 1.5-1.5z"/></svg> Stop Audio`;
      if (statusText) statusText.textContent = 'AI Interviewer: Speaking question aloud...';
      this.startMouthAnimation();
    } else {
      if (stage) stage.classList.remove('speaking');
      if (avatarWrap) avatarWrap.classList.remove('speaking');
      if (speakBtn) speakBtn.innerHTML = `<svg width="14" height="14" fill="currentColor" viewBox="0 0 16 16"><path d="M11.536 14.01A8.47 8.47 0 0 0 14.026 8a8.47 8.47 0 0 0-2.49-6.01l-.708.707A7.48 7.48 0 0 1 13.025 8c0 2.071-.84 3.946-2.197 5.303z"/><path d="M10.121 12.596A6.48 6.48 0 0 0 12.025 8a6.48 6.48 0 0 0-1.904-4.596l-.707.707A5.48 5.48 0 0 1 11.025 8a5.48 5.48 0 0 1-1.61 3.89z"/><path d="M8.707 11.182A4.5 4.5 0 0 0 10.025 8a4.5 4.5 0 0 0-1.318-3.182L8 5.525A3.5 3.5 0 0 1 9.025 8 3.5 3.5 0 0 1 8 10.475zM6.717 3.55A.5.5 0 0 1 7 4v8a.5.5 0 0 1-.812.39L3.825 10.5H1.5A.5.5 0 0 1 1 10V6a.5.5 0 0 1 .5-.5h2.325l2.363-1.89a.5.5 0 0 1 .529-.06"/></svg> Read Aloud`;
      if (statusText) statusText.textContent = 'AI Interviewer: Ready • Timer active';
      this.stopMouthAnimation();
    }
  }

  // Animate the AI face's mouth path between open/closed shapes while speaking,
  // giving a real (if stylized) talking / lip-sync impression.
  startMouthAnimation() {
    this.stopMouthAnimation();
    const mouthPath = document.getElementById('ai-mouth-path');
    if (!mouthPath) return;

    const shapes = [
      'M 46,78 Q 60,82 74,78',
      'M 44,76 Q 60,92 76,76',
      'M 46,77 Q 60,86 74,77',
      'M 45,76 Q 60,90 75,76'
    ];
    let i = 0;
    this.mouthInterval = setInterval(() => {
      i = (i + 1) % shapes.length;
      mouthPath.setAttribute('d', shapes[i]);
    }, 130);
  }

  stopMouthAnimation() {
    if (this.mouthInterval) {
      clearInterval(this.mouthInterval);
      this.mouthInterval = null;
    }
    const mouthPath = document.getElementById('ai-mouth-path');
    if (mouthPath) mouthPath.setAttribute('d', 'M 46,78 Q 60,82 74,78');
  }

  setListeningState(listening) {
    this.isListening = listening;
    const stage = document.getElementById('talking-ai-stage');
    const avatarWrap = document.getElementById('ai-face-hologram');
    const micBtn = document.getElementById('btn-voice-dictation');
    const statusText = document.getElementById('ai-avatar-status-text');
    const micStatusLabel = document.getElementById('mic-status-label');

    if (listening) {
      if (stage) stage.classList.add('listening');
      if (avatarWrap) avatarWrap.classList.add('listening');
      if (micBtn) micBtn.classList.add('btn-danger');
      if (statusText) statusText.textContent = 'AI Interviewer: Listening to your response...';
      if (micStatusLabel) micStatusLabel.textContent = '🔴 Recording — tap the mic again to stop';
    } else {
      if (stage) stage.classList.remove('listening');
      if (avatarWrap) avatarWrap.classList.remove('listening');
      if (micBtn) micBtn.classList.remove('btn-danger');
      if (statusText) statusText.textContent = this.voiceEnabled ? 'AI Interviewer: Ready • Timer active' : 'AI Interviewer: Voice narration is off';
      if (micStatusLabel) micStatusLabel.textContent = 'Tap the mic to dictate your answer by voice';
    }
  }

  setIdleState() {
    const stage = document.getElementById('talking-ai-stage');
    const avatarWrap = document.getElementById('ai-face-hologram');
    const statusText = document.getElementById('ai-avatar-status-text');
    if (stage) {
      stage.classList.remove('speaking');
      stage.classList.remove('listening');
    }
    if (avatarWrap) {
      avatarWrap.classList.remove('speaking');
      avatarWrap.classList.remove('listening');
    }
    if (statusText) {
      statusText.textContent = 'AI Interviewer: Ready • Timer active';
    }
  }

  // Check for spoken Voice Commands during microphone recording
  checkVoiceCommand(spokenText) {
    if (!spokenText || typeof spokenText !== 'string') return false;
    const clean = spokenText.toLowerCase().trim();

    // Command: Next Question
    if (clean.includes('next question') || clean.includes('go to next question') || clean.endsWith('next question')) {
      showToast('Voice Command Recognized: Next Question', 'info');
      if (this.speechRecognition) {
        try { this.speechRecognition.stop(); } catch (e) {}
      }
      this.setListeningState(false);
      setTimeout(() => this.proceedNextQuestion(), 300);
      return true;
    }

    // Command: Skip Question
    if (clean.includes('skip question') || clean.includes('skip this question')) {
      showToast('Voice Command Recognized: Skip Question', 'info');
      if (this.speechRecognition) {
        try { this.speechRecognition.stop(); } catch (e) {}
      }
      this.setListeningState(false);
      setTimeout(() => this.skipQuestion(), 300);
      return true;
    }

    // Command: Repeat / Read Question Aloud
    if (clean.includes('repeat question') || clean.includes('read question') || clean.includes('speak question') || clean.includes('read aloud')) {
      showToast('Voice Command Recognized: Read Question', 'info');
      this.readQuestionAloud();
      return true;
    }

    // Command: Clear Answer
    if (clean.includes('clear answer') || clean.includes('delete answer') || clean.includes('erase answer')) {
      showToast('Voice Command Recognized: Clear Answer', 'info');
      const textarea = document.getElementById('sim-answer-textarea');
      if (textarea) {
        textarea.value = '';
        this.updateWordCount('');
      }
      this.preDictationText = '';
      if (this.answers[this.currentIndex]) {
        this.answers[this.currentIndex].candidateAnswer = '';
      }
      return true;
    }

    // Command: Pause Timer
    if (clean.includes('pause timer') || clean.includes('pause interview')) {
      if (!this.isPaused) {
        showToast('Voice Command Recognized: Timer Paused', 'info');
        this.togglePause();
      }
      return true;
    }

    // Command: Resume Timer
    if (clean.includes('resume timer') || clean.includes('resume interview')) {
      if (this.isPaused) {
        showToast('Voice Command Recognized: Timer Resumed', 'info');
        this.togglePause();
      }
      return true;
    }

    // Command: Submit / Finish Interview
    if (clean.includes('finish interview') || clean.includes('submit interview') || clean.includes('end interview')) {
      showToast('Voice Command Recognized: Complete Interview', 'info');
      if (this.speechRecognition) {
        try { this.speechRecognition.stop(); } catch (e) {}
      }
      this.setListeningState(false);
      setTimeout(() => this.finishSession(), 300);
      return true;
    }

    return false;
  }

  // Clean transcript and prevent repeating words or immediate adjacent duplicates
  cleanTranscript(text) {
    if (!text || typeof text !== 'string') return '';
    const words = text.trim().split(/\s+/);
    const cleaned = [];
    for (let i = 0; i < words.length; i++) {
      const w = words[i];
      const prev = cleaned[cleaned.length - 1];
      if (!prev || w.toLowerCase() !== prev.toLowerCase()) {
        cleaned.push(w);
      }
    }
    return cleaned.join(' ');
  }

  // Voice to Text Dictation (Clean streaming without word doubling)
  toggleVoiceDictation() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      showToast('Voice dictation is not supported in this browser. Please type your answer.', 'info');
      return;
    }

    // If AI is currently speaking aloud, silence it before opening mic so mic doesn't hear AI
    if (this.isSpeaking) {
      window.speechSynthesis.cancel();
      this.setSpeakingState(false);
    }

    if (this.isListening) {
      if (this.speechRecognition) {
        try { this.speechRecognition.stop(); } catch (e) {}
      }
      this.setListeningState(false);
      return;
    }

    try {
      const textarea = document.getElementById('sim-answer-textarea');
      this.preDictationText = textarea ? textarea.value.trim() : '';

      this.speechRecognition = new SpeechRecognition();
      this.speechRecognition.continuous = true;
      this.speechRecognition.interimResults = true;
      this.speechRecognition.lang = 'en-US';

      this.speechRecognition.onstart = () => {
        this.setListeningState(true);
        showToast('Microphone active. Speak your answer or say voice commands ("next question", "repeat question")...', 'info');
      };

      this.speechRecognition.onresult = (event) => {
        let sessionFinal = '';
        let sessionInterim = '';

        // Iterate through all results to build fresh transcript without cumulative duplication
        for (let i = 0; i < event.results.length; ++i) {
          const res = event.results[i];
          const text = res[0] ? res[0].transcript : '';
          if (res.isFinal) {
            sessionFinal += text + ' ';
          } else {
            sessionInterim += text + ' ';
          }
        }

        // Check if spoken phrase is a voice command
        const recentSpoken = (sessionFinal + ' ' + sessionInterim).trim();
        if (this.checkVoiceCommand(recentSpoken)) {
          return;
        }

        const cleanSessionSpoken = this.cleanTranscript(sessionFinal.trim() + (sessionInterim ? ' ' + sessionInterim.trim() : ''));

        // Assemble cleanly: existing textarea text + current spoken text
        let combined = this.preDictationText;
        if (cleanSessionSpoken) {
          combined = combined ? `${combined} ${cleanSessionSpoken}` : cleanSessionSpoken;
        }

        if (textarea) {
          textarea.value = combined;
          this.updateWordCount(combined);
        }
      };

      this.speechRecognition.onerror = (e) => {
        if (e.error !== 'no-speech') {
          console.warn('Speech recognition notice:', e.error);
        }
        this.setListeningState(false);
      };

      this.speechRecognition.onend = () => {
        this.setListeningState(false);
        if (textarea && this.answers[this.currentIndex]) {
          this.answers[this.currentIndex].candidateAnswer = textarea.value.trim();
        }
      };

      this.speechRecognition.start();
    } catch (e) {
      console.error(e);
      showToast('Could not initialize microphone.', 'error');
      this.setListeningState(false);
    }
  }
}

// Global simulator singleton
const interviewSimulator = new InterviewSimulator();
