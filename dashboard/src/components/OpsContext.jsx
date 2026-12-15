import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ACTORS } from "../utils.js";

export const IS_HTTP = typeof location !== "undefined" && location.protocol.startsWith("http");

// Decisions that open WhatsApp on the customer's number with the message ready.
const WA_DECISIONS = new Set(["collection:remind", "credit:hold", "credit:release", "cross:offered"]);

// The tab must be opened inside the click (before any await) or the browser blocks it as a popup.
function openBlank() {
  try {
    return window.open("about:blank", "_blank");
  } catch {
    return null;
  }
}

function finishTab(win, url) {
  if (url) {
    if (win && !win.closed) win.location.href = url;
    else window.open(url, "_blank");
  } else if (win && !win.closed) {
    win.close();
  }
}

const OpsContext = createContext(null);

export const useOps = () => useContext(OpsContext);

export function OpsProvider({ children }) {
  const [st, setSt] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [messages, setMessages] = useState({});
  const toastTimer = useRef(null);

  const [actor, setActorState] = useState(() => {
    try {
      return localStorage.getItem("abosetta-actor") || "";
    } catch {
      return "";
    }
  });

  const setActor = (next) => {
    setActorState(next);
    try {
      localStorage.setItem("abosetta-actor", next);
    } catch {
      // ignore storage failure
    }
  };

  const flash = useCallback((msg) => {
    setToast(msg);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(""), 5000);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimer.current) clearTimeout(toastTimer.current);
    };
  }, []);

  const load = useCallback(async () => {
    if (!IS_HTTP) return;
    try {
      const res = await fetch("api/state");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setSt(data);
      setErr("");
    } catch {
      setErr("السيرفر مش شغال");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const call = async (path, body) => {
    setBusy(true);
    try {
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body || {}),
      });
      let data = {};
      try {
        data = await res.json();
      } catch {
        data = {};
      }
      if (!res.ok || data.ok === false) {
        flash(data.error || data.summary || "حصل خطأ");
        return data;
      }
      if (data.summary) flash(data.summary);
      await load();
      return data;
    } catch {
      flash("مقدرناش نوصل للسيرفر");
      return null;
    } finally {
      setBusy(false);
    }
  };

  const decide = async (kind, item_id, decision, extra = {}) => {
    if (!actor) {
      flash("اختار الأول مين بياخد القرار من الشريط الجانبي");
      return null;
    }
    const win = WA_DECISIONS.has(`${kind}:${decision}`) ? openBlank() : null;
    const res = await call("api/decide", { kind, item_id, decision, actor, ...extra });
    finishTab(win, res && res.ok !== false ? res.wa_url : null);
    if (res && res.ok !== false) {
      const msgKey = `${kind}:${item_id}`;
      if (decision === "reopen") {
        setMessages((prev) => {
          if (!prev[msgKey]) return prev;
          const next = { ...prev };
          delete next[msgKey];
          return next;
        });
      } else if (res.message_ar) {
        setMessages((prev) => ({ ...prev, [msgKey]: res.message_ar }));
      }
    }
    return res;
  };

  const run = async (wf) => {
    if (!actor) {
      flash("اختار الأول مين بياخد القرار من الشريط الجانبي");
      return null;
    }
    const res = await call(`api/run/${wf}`, { actor });
    if (res && res.reload) setTimeout(() => location.reload(), 2500);
    return res;
  };

  const setPhone = async (party_id, phone) => {
    if (!actor) {
      flash("اختار الأول مين بياخد القرار من الشريط الجانبي");
      return null;
    }
    return call("api/phone", { party_id, phone, actor });
  };

  // A number fixed from the dashboard wins over the one in the data.
  const phoneOf = useCallback(
    (r) => {
      const fixed = st?.phones?.[r.party_id];
      return fixed ? { phone: fixed, ok: true, fixed: true } : { phone: r.phone, ok: !!r.phone_ok, fixed: false };
    },
    [st]
  );
  const dec = useCallback((kind, id) => st?.decisions?.[kind]?.[id], [st]);
  const msgOf = useCallback((kind, id) => messages[`${kind}:${id}`] || "", [messages]);

  return (
    <OpsContext.Provider
      value={{
        live: IS_HTTP && !!st,
        isHttp: IS_HTTP,
        st,
        err,
        busy,
        actor,
        setActor,
        decide,
        run,
        setPhone,
        phoneOf,
        dec,
        msgOf,
        toast,
      }}
    >
      {children}
    </OpsContext.Provider>
  );
}

export function ActorPick() {
  const { live, isHttp, actor, setActor, err } = useOps();
  if (!isHttp) {
    return (
      <div className="actor-box off">
        <div className="actor-head">
          <span className="status-dot" />
          وضع القراية بس
        </div>
        <div className="actor-hint">شغّل <code>python app/server.py</code> عشان الزراير تشتغل</div>
      </div>
    );
  }
  if (!live) {
    return (
      <div className="actor-box off">
        <div className="actor-head">
          <span className="status-dot" />
          {err || "بيوصل للسيرفر…"}
        </div>
        <div className="actor-hint">اتأكد إن <code>app/server.py</code> شغال</div>
      </div>
    );
  }
  return (
    <div className="actor-box live">
      <div className="actor-head">
        <span className="status-dot live" />
        متصل بالسيرفر
      </div>
      <select aria-label="اختيار المسؤول" value={actor} onChange={(e) => setActor(e.target.value)}>
        <option value="">مين بياخد القرار؟</option>
        {Object.entries(ACTORS).map(([k, label]) => (
          <option key={k} value={k}>
            {label}
          </option>
        ))}
      </select>
    </div>
  );
}

export function Toast() {
  const { toast } = useOps();
  if (!toast) return null;
  return (
    <div className="toast" role="status" aria-live="polite">
      {toast}
    </div>
  );
}
