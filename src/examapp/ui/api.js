// Python（desktop/api.py）の呼び出し。Windows アプリでは pywebview、開発・画面テストでは HTTP。
class ApiError extends Error {}
const pywebviewReady = location.protocol === "file:" || window.pywebview
  ? new Promise(res => { if (window.pywebview?.api) res(); else window.addEventListener("pywebviewready", () => res(), { once: true }); })
  : Promise.resolve();
const api = new Proxy({}, {
  get: (_, name) => async (...args) => {
    await pywebviewReady;
    let res;
    if (window.pywebview?.api) res = await window.pywebview.api[name](...args);
    else {
      const r = await fetch(`api/${name}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args) });
      res = await r.json();
    }
    if (!res.ok) throw new ApiError(res.error);
    return res.data;
  },
});
const fileToB64 = f => new Promise((res, rej) => {
  const r = new FileReader();
  r.onload = () => res(String(r.result).split(",")[1]);
  r.onerror = () => rej(r.error);
  r.readAsDataURL(f);
});
