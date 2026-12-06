"use strict";
const el = id => document.getElementById(id);
let work, data;
const saved = JSON.parse(localStorage.getItem("oficina.trabalhos") || "{}");
function choices(select, entries) {
  select.replaceChildren(...entries.map(([key, text]) => new Option(text, key)));
}
function listWorks() {
  choices(el("works"), [["", "Selecione"], ...Object.entries(saved)]);
  el("works").value = work || "";
}
async function api(path, options) {
  const res = await fetch("/api/oficina" + path, options);
  const body = await res.json();
  if (!res.ok) throw Error(typeof body.detail === "string" ? body.detail : "Confira os campos informados.");
  return body;
}
async function action(button, fn) {
  button.disabled = true;
  el("status").textContent = "Aguarde…";
  try { await fn(); el("status").textContent = "Pronto."; }
  catch (err) { el("status").textContent = err.message; }
  finally { button.disabled = false; }
}
function sourcePage(id, number = 1) {
  const source = data.sources.find(item => item.id === id);
  el("source").value = id;
  choices(el("page"), source.pages.map((_, i) => [i+1, i+1]));
  el("page").value = number;
  el("passage").textContent = source.pages[number-1] || "Página sem texto selecionável.";
  el("pdf").href = "/api/oficina/" + work + "/pdf/" + id;
}
async function openWork(id) {
  const next = await api("/" + id);
  work = id; data = next; saved[id] = next.topic;
  localStorage.setItem("oficina.trabalhos", JSON.stringify(saved)); listWorks();
  el("project").hidden = false; el("topic").textContent = next.topic;
  choices(el("source"), next.sources.map(s => [s.id, s.name]));
  sourcePage(next.sources[0].id);
  renderAnalysis(el("matrix-content"), next.analyses.matriz);
  choices(el("section"), next.sections.map(s => [s.id, s.title]));
  showSection();
  renderAnalysis(el("plan-content"), next.analyses.plano);
  el("approve-plan").hidden = !!next.analyses.aprovado;
  el("approve-plan").elements.titles.value = (next.analyses.plano?.items || []).map(i => i.label).join("\n");
  el("evaluation").replaceChildren();
}
el("new-work").onsubmit = e => {
  e.preventDefault();
  action(e.submitter, async () => {
    const result = await api("", {method:"POST", body:new FormData(el("new-work"))});
    await openWork(result.id);
  });
};
el("works").onchange = e => { if(e.target.value) action(e.target, () => openWork(e.target.value)); };
el("source").onchange = e => sourcePage(e.target.value);
el("page").onchange = e => sourcePage(el("source").value, Number(e.target.value));
listWorks();
fetch("/api/history").then(r => r.ok ? r.json() : {items:[]}).then(({items}) => {
  choices(el("history"), [["","Começar em branco"],...items.filter(i => !i.is_dossie).map(i => [i.files.md,i.titulo])]);
}).catch(() => { el("status").textContent = "O acervo está indisponível. Você pode colar o texto da seção."; });
function renderAnalysis(box, result) {
  box.replaceChildren();
  if (!result) return;
  for (const item of result.items) {
    const row = document.createElement("p");
    const label = document.createElement("strong");
    label.textContent = item.label + " · ";
    const source = data.sources.find(s => s.id === item.source);
    const link = document.createElement("button");
    link.type = "button"; link.textContent = source.name + " · pág. " + item.page;
    link.onclick = () => {
      sourcePage(item.source, item.page);
      const view = el("passage"), page = view.textContent, index = page.indexOf(item.quote);
      if (index >= 0) {
        const highlight = document.createElement("mark");
        highlight.textContent = item.quote;
        view.replaceChildren(page.slice(0,index), highlight, page.slice(index+item.quote.length));
        highlight.scrollIntoView({block:"center"});
      }
      view.focus({preventScroll:true});
    };
    row.append(label, item.text, " ", link); box.append(row);
  }
  const notes = document.createElement("p");
  notes.textContent = [result.pending, result.model, result.seconds + " s",
    result.tokens == null ? "Consumo não informado" : result.tokens + " tokens"].filter(Boolean).join(" · ");
  box.append(notes);
}
el("matrix").onclick = e => action(e.target, async () => {
  const id = work, result = await api("/" + id + "/matriz", {method:"POST"});
  if (work === id) renderAnalysis(el("matrix-content"), result);
});
function selectedSection() { return data.sections.find(s => s.id === el("section").value); }
function showSection() {
  const s = selectedSection();
  el("editing").hidden = !s;
  if (!s) return;
  const current = s.versions.at(-1);
  choices(el("version"), s.versions.map(v => [v.version, "Versão " + v.version]));
  el("version").value = Math.max(1, current.version-1);
  el("new-body").textContent = current.body;
  renderAnalysis(el("review-content"), current.analysis);
  compareVersion();
}
function compareVersion() {
  const s = selectedSection(), v = s.versions.find(v => v.version === Number(el("version").value));
  el("old-body").textContent = v.body;
  el("restore").disabled = v.version === s.versions.at(-1).version;
}
el("section").onchange = showSection;
el("version").onchange = compareVersion;
function postJSON(path, data) {
  return api(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
}
async function updateSection(path, payload) {
  const id = work, result = await postJSON("/" + id + "/secoes" + path, payload);
  if (work !== id) return;
  await openWork(id); el("section").value = result.id; showSection();
}
el("new-section").onsubmit = e => {
  e.preventDefault();
  action(e.submitter, async () => { await updateSection("", Object.fromEntries(new FormData(e.target))); e.target.reset(); });
};
el("revise").onsubmit = e => {
  e.preventDefault();
  const s = selectedSection();
  action(e.submitter, () => updateSection("/" + s.id + "/revisar", {
    version:s.versions.at(-1).version, instruction:e.target.elements.instruction.value}));
};
el("restore").onclick = e => {
  const s = selectedSection();
  action(e.target, () => updateSection("/" + s.id + "/restaurar", {
    version:s.versions.at(-1).version, target:Number(el("version").value)}));
};
el("export").onclick = () => {
  const lines = ["# " + data.topic];
  for (const s of data.sections) {
    const v = s.versions.at(-1);
    lines.push("## " + s.title, v.body);
    for (const item of v.analysis?.items || []) {
      const source = data.sources.find(doc => doc.id === item.source);
      lines.push(source.name + ", p. " + item.page + " — “" + item.quote + "”");
    }
    if (v.analysis?.pending) lines.push("Pendências de conferência — " + v.analysis.pending);
  }
  const url = URL.createObjectURL(new Blob([lines.join("\n\n")], {type:"text/markdown;charset=utf-8"}));
  const link = document.createElement("a"); link.href = url; link.download = "manuscrito.md"; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
el("plan").onclick = e => action(e.target, async () => {
  const id = work, result = await api("/"+id+"/plano", {method:"POST"});
  if (work !== id) return;
  renderAnalysis(el("plan-content"), result);
  el("approve-plan").elements.titles.value = result.items.map(i => i.label).join("\n");
});
el("approve-plan").onsubmit = e => {
  e.preventDefault();
  const id = work, titles = e.target.elements.titles.value.split("\n").map(t => t.trim()).filter(Boolean);
  action(e.submitter, async () => {
    await postJSON("/"+id+"/plano/aprovar", {titles}); if (work === id) await openWork(id);
  });
};
el("evaluate").onclick = e => action(e.target, async () => {
  const id = work, result = await api("/"+id+"/avaliar", {method:"POST"});
  if (work === id) renderAnalysis(el("evaluation"), result);
});
