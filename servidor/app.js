"use strict";

// Data is always inserted with textContent, never as HTML.
const csrf = document.querySelector('meta[name="csrf-token"]').content;
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...hijos) {
  const nodo = document.createElement(tag);
  for (const [clave, valor] of Object.entries(props)) {
    if (clave === "texto") nodo.textContent = valor;
    else if (clave === "clase") nodo.className = valor;
    else nodo.setAttribute(clave, valor);
  }
  for (const hijo of hijos) if (hijo) nodo.append(hijo);
  return nodo;
}

function enlace(url, texto) {
  const seguro = /^https?:\/\//i.test(url || "") ? url : "#";
  return el("a", { href: seguro, target: "_blank", rel: "noopener noreferrer", texto });
}

function fecha(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" }) + " UTC";
}

async function api(ruta, opciones = {}) {
  const r = await fetch(ruta, { headers: { "X-CSRF-Token": csrf }, ...opciones });
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(datos.error || `HTTP ${r.status}`);
  return datos;
}

function mostrarError(e) {
  const p = $("error");
  p.textContent = `Something went wrong: ${e.message}`;
  p.hidden = false;
}

function marcarEjemplo(datos) {
  if (datos.origen === "ejemplo") $("aviso-ejemplo").hidden = false;
}

async function cargarRadar() {
  const datos = await api("/api/radar");
  marcarEjemplo(datos);
  const lista = $("radar-lista");
  lista.replaceChildren();
  $("radar-meta").textContent = datos.fecha ? `Radar for ${datos.fecha}` : "";
  $("radar-vacio").hidden = datos.radar.length > 0;
  for (const item of datos.radar) {
    const datosItem = el("div", { clase: "datos" },
      el("span", { texto: item.fuente }),
      el("span", { clase: "etiqueta", texto: item.plataforma }),
      item.publicado_en ? el("span", { texto: fecha(item.publicado_en) }) : null,
    );
    if (datos.origen === "base") {
      const boton = el("button", { clase: "ocultar", type: "button", texto: "Hide" });
      boton.addEventListener("click", async () => {
        boton.disabled = true;
        try {
          await api(`/api/items/${item.id}/ocultar`, { method: "POST" });
          li.remove();
        } catch (e) { boton.disabled = false; mostrarError(e); }
      });
      datosItem.append(boton);
    }
    const li = el("li", { clase: "item" },
      enlace(item.url, item.titular),
      el("span", { clase: "puntos", title: "Score", texto: `${item.puntos} pts` }),
      item.resumen ? el("p", { clase: "resumen", texto: item.resumen }) : null,
      datosItem,
    );
    lista.append(li);
  }
}

async function cargarTendencias() {
  const datos = await api("/api/tendencias");
  marcarEjemplo(datos);
  const filas = $("tendencias-filas");
  filas.replaceChildren();
  const terminos = datos.terminos || [];
  $("tendencias-meta").textContent = datos.semana_inicio ? `${datos.semana_inicio} to ${datos.semana_fin}` : "";
  $("tendencias-vacio").hidden = terminos.length > 0;
  for (const t of terminos) {
    filas.append(el("tr", {},
      el("td", { texto: t.termino }),
      el("td", { clase: "num", texto: String(t.menciones) }),
      el("td", { clase: "num", texto: String(t.fuentes_distintas) }),
      el("td", { texto: t.origen === "palabra_clave" ? "keyword" : "frequent word" }),
    ));
  }
}

async function cargarResumen() {
  const datos = await api("/api/resumen");
  marcarEjemplo(datos);
  const caja = $("resumen-tarjetas");
  caja.replaceChildren();
  const tarjetas = datos.tarjetas || [];
  const partes = [];
  if (datos.semana_inicio) partes.push(`${datos.semana_inicio} to ${datos.semana_fin}`);
  if (datos.proveedor) partes.push(`provider: ${datos.proveedor}`);
  $("resumen-meta").textContent = partes.join(" · ");
  $("resumen-vacio").hidden = tarjetas.length > 0;
  for (const t of tarjetas) {
    const fuentes = el("ul");
    for (const ev of t.evidencias || []) fuentes.append(el("li", {}, enlace(ev.url, ev.titular), ` (${ev.fuente})`));
    caja.append(el("article", { clase: "tarjeta" },
      el("h3", { texto: t.titulo }),
      el("p", { texto: t.resumen }),
      fuentes,
    ));
  }
}

const cargadores = { radar: cargarRadar, tendencias: cargarTendencias, resumen: cargarResumen };
const pestanas = [...document.querySelectorAll('[role="tab"]')];

function abrir(vista) {
  for (const p of pestanas) {
    const activa = p.dataset.vista === vista;
    p.setAttribute("aria-selected", String(activa));
    p.tabIndex = activa ? 0 : -1;
    $(`vista-${p.dataset.vista}`).hidden = !activa;
  }
  $("error").hidden = true;
  cargadores[vista]().catch(mostrarError);
}

pestanas.forEach((p, n) => {
  p.addEventListener("click", () => abrir(p.dataset.vista));
  p.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    const siguiente = pestanas[(n + (e.key === "ArrowRight" ? 1 : pestanas.length - 1)) % pestanas.length];
    siguiente.focus();
    abrir(siguiente.dataset.vista);
  });
});

api("/api/version").then((d) => { $("version").textContent = `v${d.version}`; }).catch(() => {});
abrir("radar");
