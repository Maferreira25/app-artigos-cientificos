let modelRequest = 0;

async function loadModelSettings() {
  loadProviderSettings();
  const list = document.getElementById("settings-models");
  const feedback = document.getElementById("models-feedback");
  const save = document.getElementById("save-models");
  const request = ++modelRequest;
  list.replaceChildren();
  list.inert = false;
  save.disabled = true;
  feedback.textContent = "Consultando o catálogo do OpenRouter…";
  try {
    const response = await fetch("/api/config/models");
    if (!response.ok) throw new Error("Não foi possível consultar os modelos. Reabra esta janela para tentar novamente.");
    const {roles, current, options, provider, warning} = await response.json();
    if (request !== modelRequest) return;
    const changes = {};
    for (const [role, label] of Object.entries(roles)) {
      const row = document.createElement("div");
      row.className = "model-choice";
      const title = document.createElement("label");
      const select = document.createElement("select");
      const quality = document.createElement("p");
      title.textContent = label;
      select.id = title.htmlFor = "model-" + role;
      select.className = "form-input";
      quality.id = select.id + "-quality";
      select.setAttribute("aria-describedby", quality.id);
      const opcional = role === "counter_review" || role === "arbiter";
      if (opcional) select.add(new Option("Desativado", ""));
      for (const [id, entry] of Object.entries(options)) select.add(new Option(entry.name, id));
      if (current[role] && !options[current[role]]) select.add(new Option(current[role] + " (configurado)", current[role]));
      select.value = current[role];
      select.disabled = (!Object.keys(options).length && !opcional) || (provider !== "openrouter" && role !== "research_advisor");
      const describe = () => {
        quality.textContent = opcional
          ? (role === "counter_review"
            ? "Ative os dois papéis com modelos de três desenvolvedores distintos. Há chamadas adicionais cobradas pelo OpenRouter."
            : "Só recebe as divergências. Confira se o perfil escolhido mantém os três desenvolvedores distintos.")
          : options[select.value]?.quality || "Modelo configurado para esta etapa.";
      };
      describe();
      select.onchange = () => {
        if (select.value === current[role]) delete changes[role];
        else changes[role] = select.value;
        describe();
        save.disabled = !Object.keys(changes).length;
        feedback.textContent = save.disabled ? "" : "Alterações prontas para salvar.";
      };
      row.append(title, select, quality);
      list.append(row);
    }
    feedback.textContent = !Object.keys(options).length ? (warning || "Nenhuma opção disponível agora.") :
      provider === "openrouter" ? "As escolhas valem para as próximas execuções." :
      "A orientação usa OpenRouter. Para alterar as demais etapas, configure LLM_PROVIDER=openrouter.";
    save.onclick = async () => {
      save.disabled = true;
      list.inert = true;
      feedback.textContent = "Salvando…";
      try {
        const result = await fetch("/api/config/models", {
          method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({models: changes})
        });
        if (!result.ok) {
          const failure = await result.json().catch(() => ({}));
          throw new Error(typeof failure.detail === "string" ? failure.detail : "Falha ao salvar os modelos.");
        }
        for (const role of Object.keys(changes)) {
          if (current[role] && !options[current[role]]) {
            const select = document.getElementById("model-" + role);
            if (request === modelRequest) Array.from(select.options).find(option => option.value === current[role])?.remove();
          }
        }
        Object.assign(current, changes);
        for (const key of Object.keys(changes)) delete changes[key];
        if (request === modelRequest) feedback.textContent = "Modelos salvos para as próximas execuções.";
        loadSystemConfig();
      } catch (error) {
        if (request === modelRequest) {
          feedback.textContent = error.message;
          save.disabled = false;
        }
      } finally {
        if (request === modelRequest) list.inert = false;
      }
    };
  } catch (error) {
    if (request === modelRequest) feedback.textContent = error.message;
  }
}

async function loadProviderSettings() {
  const provEl = document.getElementById("prov-llm-provider");
  const gemEl = document.getElementById("prov-gemini-key");
  const gemExtEl = document.getElementById("prov-gemini-extras");
  const orEl = document.getElementById("prov-openrouter-key");
  const gptEl = document.getElementById("prov-fallback-gpt");
  const dsEl = document.getElementById("prov-fallback-deepseek");
  const fb = document.getElementById("providers-feedback");
  const saveBtn = document.getElementById("save-providers");
  if (!provEl || !saveBtn) return;

  const aplicarEstado = (data) => {
    provEl.value = data.llm_provider || "openrouter";
    gemEl.value = "";
    gemEl.placeholder = data.gemini_api_key_configured ? `Configurada (${data.gemini_api_key_masked})` : "Nenhuma chave configurada";
    gemExtEl.value = "";
    gemExtEl.placeholder = data.gemini_extra_keys_count ? `${data.gemini_extra_keys_count} chave(s) extra(s) configurada(s)` : "chave2, chave3...";
    orEl.value = "";
    orEl.placeholder = data.openrouter_api_key_configured ? `Configurada (${data.openrouter_api_key_masked})` : "Nenhuma chave configurada";
    gptEl.value = data.fallback_gpt_model || "openai/gpt-4o-mini";
    dsEl.value = data.fallback_deepseek_model || "deepseek/deepseek-chat";
  };

  try {
    const res = await fetch("/api/config/providers");
    if (res.ok) aplicarEstado(await res.json());
  } catch (_) {}

  saveBtn.onclick = async () => {
    saveBtn.disabled = true;
    fb.textContent = "Salvando chaves…";
    try {
      const payload = {
        llm_provider: provEl.value,
        fallback_gpt_model: gptEl.value.trim(),
        fallback_deepseek_model: dsEl.value.trim(),
      };
      if (gemEl.value.trim()) payload.gemini_api_key = gemEl.value.trim();
      if (gemExtEl.value.trim()) payload.gemini_api_keys = gemExtEl.value.trim();
      if (orEl.value.trim()) payload.openrouter_api_key = orEl.value.trim();
      const res = await fetch("/api/config/providers", {
        method: "PUT",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === "string" ? err.detail : "Falha ao salvar chaves.");
      }
      aplicarEstado(await res.json());
      fb.textContent = "Chaves e fallback salvos.";
      loadModelSettings();
    } catch (err) {
      fb.textContent = err.message;
    } finally {
      saveBtn.disabled = false;
    }
  };
}
