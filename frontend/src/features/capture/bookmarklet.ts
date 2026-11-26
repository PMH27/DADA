/**
 * Bookmarklet de captura: s'executa a la pàgina que la persona ja està veient i obre una finestra de DADA amb només
 * metadades públiques (titular, entradeta, URL, data). Res no surt de la pàgina cap a cap servidor des del bookmarklet:
 * les dades viatgen al fragment (#...) de la URL de DADA i la persona les revisa i les desa des de DADA.
 *
 * Per què no un `fetch` directe a localhost:8100: el CSP de moltes webs de premsa el bloquejaria, i obligaria a obrir
 * CORS a qualsevol origen. Amb aquest disseny l'endpoint només accepta l'origen de DADA.
 * El cos de l'article no es llegeix mai.
 */

export const CAPTURE_PATH = "/captura";
const MAX = { title: 300, summary: 1200, url: 2000 };

export interface CapturePayload {
  title: string;
  summary: string;
  url: string;
  published_at: string | null;
}

/** Cos de la funció del bookmarklet (sense el prefix `javascript:`). Només ASCII i sense `#` ni `%`. */
export function captureScript(origin: string): string {
  const target = JSON.stringify(origin + CAPTURE_PATH);
  return (
    "(function(){var d=document;" +
    "function m(n){var e=d.querySelector('meta[property=\"'+n+'\"],meta[name=\"'+n+'\"]');return(e&&e.content)||''}" +
    "var t=m('og:title')||d.title||'',s=m('og:description')||m('description')||'',p=m('article:published_time')||'';" +
    "var l=d.querySelectorAll('script[type=\"application/ld+json\"]');" +
    "for(var i=0;i<l.length;i++){var j;try{j=JSON.parse(l[i].textContent)}catch(e){continue}" +
    "var a=[].concat((j&&j['@graph'])||j);" +
    "for(var k=0;k<a.length;k++){if(a[k]&&a[k].headline){t=a[k].headline||t;p=a[k].datePublished||p;i=l.length;break}}}" +
    "var c=d.querySelector('link[rel=\"canonical\"]');var u=(c&&c.href)||location.href;" +
    "window.open(" + target + "+String.fromCharCode(35)+encodeURIComponent(JSON.stringify({title:t,summary:s,url:u,published_at:p||null}))," +
    "'dada_captura','width=760,height=760')})()"
  );
}

export function buildBookmarklet(origin: string): string {
  return "javascript:" + captureScript(origin);
}

/** Descodifica el fragment (`#...`) que ha creat el bookmarklet. Retorna null si no és vàlid. */
export function decodeCapture(hash: string): CapturePayload | null {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  if (!raw) return null;
  try {
    const o = JSON.parse(decodeURIComponent(raw)) as Partial<CapturePayload>;
    if (typeof o.title !== "string" || typeof o.url !== "string") return null;
    const url = o.url.slice(0, MAX.url);
    if (!/^https?:\/\//i.test(url)) return null;
    return {
      title: o.title.trim().slice(0, MAX.title),
      summary: typeof o.summary === "string" ? o.summary.trim().slice(0, MAX.summary) : "",
      url,
      published_at: typeof o.published_at === "string" && o.published_at ? o.published_at : null,
    };
  } catch {
    return null;
  }
}
