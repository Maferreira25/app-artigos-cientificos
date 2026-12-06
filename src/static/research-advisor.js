(() => {
  const byId = id => document.getElementById(id);
  const dialog = byId("advisor");
  const input = byId("advisor-input");
  const status = byId("advisor-status");
  const log = byId("advisor-log");
  const preview = byId("advisor-preview");
  const turns = [];
  let proposal = null;
  let pending = false;

  byId("open-advisor").onclick = () => dialog.showModal();
  byId("advisor-reset").onclick = () => {
    if ((turns.length || input.value) && !window.confirm("Começar uma nova conversa e apagar esta orientação?")) return;
    turns.length = 0;
    proposal = null;
    log.replaceChildren();
    preview.hidden = true;
    input.value = "";
    status.textContent = "";
    byId("advisor-send").disabled = false;
    input.focus();
  };

  function message(author, content, className) {
    const line = document.createElement("p");
    const label = document.createElement("strong");
    label.textContent = author;
    line.className = className;
    line.append(label, document.createElement("br"), content);
    log.append(line);
    return line;
  }

  byId("advisor-form").onsubmit = async event => {
    event.preventDefault();
    const pergunta = input.value.trim();
    if (!pergunta || pending || turns.length > 16) return;
    pending = true;
    input.readOnly = true;
    byId("advisor-send").disabled = true;
    byId("advisor-reset").disabled = true;
    byId("advisor-apply").disabled = true;
    const line = message("Você", pergunta, "student");
    line.scrollIntoView({block: "nearest"});
    status.textContent = "O orientador está respondendo…";
    try {
      const response = await fetch("/api/research-advisor", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          pergunta, historico: turns, idioma: byId("gen-idioma").value,
          tipo_documento: document.querySelector('[name="gen-tipo-documento"]:checked').value
        })
      });
      if (!response.ok) {
        const error = await response.json();
        throw new Error(typeof error.detail === "string" ? error.detail : "Confira sua mensagem e tente novamente.");
      }
      const reply = await response.json();
      turns.push({aluno: pergunta, orientador: reply});
      const answer = message("Orientador", reply.mensagem, "advisor-answer");
      proposal = reply.proposta;
      preview.hidden = !proposal;
      if (proposal) {
        for (const key of ["titulo", "tema", "recorte"]) byId("proposal-" + key).textContent = proposal[key];
      }
      if (dialog.open) answer.scrollIntoView({block: "start"});
      input.value = "";
      status.textContent = turns.length > 16 ? "Limite da conversa atingido. Você pode começar outra orientação." : "";
    } catch (error) {
      line.remove();
      status.textContent = error instanceof TypeError ? "Verifique a conexão e tente novamente." : error.message;
    } finally {
      pending = false;
      input.readOnly = false;
      byId("advisor-send").disabled = turns.length > 16;
      byId("advisor-reset").disabled = false;
      byId("advisor-apply").disabled = false;
    }
  };

  byId("advisor-apply").onclick = () => {
    if (!proposal || pending) return;
    for (const key of ["titulo", "tema", "recorte"]) byId("gen-" + key).value = proposal[key];
    dialog.close();
    byId("gen-titulo").focus();
  };
})();
