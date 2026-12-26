/* Reusable retrieval quiz widget for CP lessons */
(function () {
  function initQuizzes() {
    const cards = Array.from(document.querySelectorAll(".quiz-card"));
    if (!cards.length) return;

    const scoreEl = document.getElementById("quiz-score");
    const resetBtn = document.getElementById("quiz-reset");

    function updateScore() {
      if (!scoreEl) return;
      const answered = cards.filter((c) => c.dataset.state).length;
      const correct = cards.filter((c) => c.dataset.state === "correct").length;
      scoreEl.textContent = `Score: ${correct} / ${cards.length} (${answered} answered)`;
    }

    cards.forEach((card) => {
      const answerIdx = Number(card.dataset.answer);
      const buttons = Array.from(card.querySelectorAll(".quiz-opt"));
      const feedback = card.querySelector(".quiz-feedback");
      if (!Number.isInteger(answerIdx) || answerIdx < 0 || answerIdx >= buttons.length) return;

      buttons.forEach((btn, idx) => {
        btn.setAttribute("aria-pressed", "false");
        btn.addEventListener("click", () => {
          if (card.dataset.state) return;
          const isRight = idx === answerIdx;
          card.dataset.state = isRight ? "correct" : "wrong";
          btn.setAttribute("aria-pressed", "true");

          buttons.forEach((b, j) => {
            b.disabled = true;
            if (j === answerIdx) b.classList.add("correct");
            else if (j === idx && !isRight) b.classList.add("wrong");
          });

          if (feedback) {
            const msg = btn.dataset.why || card.dataset.explain || "";
            feedback.textContent = (isRight ? "Correct — " : "Not quite — ") + msg;
            feedback.classList.remove("ok", "bad");
            feedback.classList.add("show", isRight ? "ok" : "bad");
          }
          updateScore();
        });
      });
    });

    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        cards.forEach((card) => {
          delete card.dataset.state;
          card.querySelectorAll(".quiz-opt").forEach((b) => {
            b.disabled = false;
            b.setAttribute("aria-pressed", "false");
            b.classList.remove("correct", "wrong");
          });
          const feedback = card.querySelector(".quiz-feedback");
          if (feedback) {
            feedback.textContent = "";
            feedback.classList.remove("show", "ok", "bad");
          }
        });
        updateScore();
      });
    }

    updateScore();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initQuizzes);
  } else {
    initQuizzes();
  }
})();
