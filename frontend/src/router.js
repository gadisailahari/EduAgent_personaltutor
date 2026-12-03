// Tiny hash router: #/app, #/m/<id>/<tab>, #/m/<id>/lesson?topic=…
import { useEffect, useState } from "react";

export function parse(hash = window.location.hash) {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  return { parts: path.split("/").filter(Boolean).map(decodeURIComponent), query: Object.fromEntries(new URLSearchParams(query)) };
}
export function useRoute() {
  const [route, setRoute] = useState(parse());
  useEffect(() => {
    const on = () => { setRoute(parse()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}
export function navigate(path, query) {
  const q = query ? "?" + new URLSearchParams(Object.entries(query).filter(([, v]) => v)).toString() : "";
  window.location.hash = path + q;
}
export const href = (path) => "#" + path;
