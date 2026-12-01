export function subscribeJob(jobId, { onUpdate, onDone, onError, pollInterval = 800 } = {}) {
  const url = `/api/jobs/${encodeURIComponent(jobId)}`;
  let active = true, source = null, timer = null, failures = 0, polling = false;

  function unsubscribe() {
    active = false;
    clearTimeout(timer);
    source?.close();
    source = null;
  }

  function update(job) {
    if (!active) return;
    onUpdate?.(job);
    if (job.stage === "done") {
      unsubscribe();
      onDone?.(job);
    } else if (job.stage === "error") {
      unsubscribe();
      onError?.(Object.assign(new Error(job.error || "处理失败"), { job, terminal: true }));
    }
  }

  async function poll() {
    if (!active) return;
    try {
      const job = await api(url);
      if (active) update(job);
    } catch (error) {
      if (!active) return;
      if (error.status === 404) {
        unsubscribe();
        error.terminal = true;
      }
      onError?.(error);
    }
    if (active) timer = setTimeout(poll, pollInterval);
  }

  function fallback() {
    if (!active || polling) return;
    polling = true;
    source?.close();
    source = null;
    poll();
  }

  if (typeof EventSource === "undefined") {
    fallback();
  } else {
    try {
      source = new EventSource(`${url}/stream`);
      source.addEventListener("update", event => {
        let job;
        try { job = JSON.parse(event.data); } catch { fallback(); return; }
        failures = 0;
        update(job);
      });
      source.addEventListener("unavailable", fallback);
      source.onerror = () => { if (source?.readyState === 2 || ++failures >= 2) fallback(); };
    } catch {
      fallback();
    }
  }
  return unsubscribe;
}

export function waitForJob(jobId, { onUpdate } = {}) {
  return new Promise((resolve, reject) => {
    subscribeJob(jobId, {
      onUpdate,
      onDone: resolve,
      onError: error => { if (error.terminal) reject(error); },
    });
  });
}

export function subscribeReadingEnrichment(articleId, { onUpdate, onSettled, onError } = {}) {
  const url = `/api/reading/${encodeURIComponent(articleId)}`;
  let active = true, source = null, timer = null, failures = 0, polls = 0, polling = false;

  function unsubscribe() {
    active = false;
    clearTimeout(timer);
    source?.close();
    source = null;
    window.removeEventListener("pagehide", unsubscribe);
  }

  function update(article) {
    if (!active) return;
    onUpdate?.(article);
    if (article.content_status === "failed" ||
        (article.content_status === "enriched" && !article.images_pending)) {
      unsubscribe();
      onSettled?.(article);
    }
  }

  async function poll() {
    if (!active) return;
    if (polls >= 30) {
      unsubscribe();
      onError?.(Object.assign(new Error("后台处理超时，可刷新页面重试"), { timeout: true }));
      return;
    }
    polls += 1;
    try {
      const article = await api(url);
      if (active) update(article);
    } catch (error) {
      if (!active) return;
      if (error.status === 404) unsubscribe();
      onError?.(error);
    }
    if (active) timer = setTimeout(poll, 2500);
  }

  function fallback() {
    if (!active || polling) return;
    polling = true;
    source?.close();
    source = null;
    timer = setTimeout(poll, 2500);
  }

  window.addEventListener("pagehide", unsubscribe);
  if (typeof EventSource === "undefined") {
    fallback();
  } else {
    try {
      source = new EventSource(`${url}/stream`);
      source.addEventListener("update", event => {
        let article;
        try { article = JSON.parse(event.data); } catch { fallback(); return; }
        failures = 0;
        update(article);
      });
      source.addEventListener("unavailable", fallback);
      source.addEventListener("timeout", () => {
        unsubscribe();
        onError?.(Object.assign(new Error("后台处理超时，可刷新页面重试"), { timeout: true }));
      });
      source.onerror = () => { if (source?.readyState === 2 || ++failures >= 2) fallback(); };
    } catch {
      fallback();
    }
  }
  return unsubscribe;
}
