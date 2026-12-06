let modelRequest = 0;

async function loadModelSettings() {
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
      for (const [id, entry] of Object.entries(options)) select.add(new Option(entry.name, id));
      if (!options[current[role]]) select.add(new Option(current[role] + " (configurado)", current[role]));
      select.value = current[role];
      select.disabled = !Object.keys(options).length || (provider !== "openrouter" && role !== "research_advisor");
      const describe = () => {
        quality.textContent = options[select.value]?.quality || "Modelo configurado para esta etapa.";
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
          if (!options[current[role]]) {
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
