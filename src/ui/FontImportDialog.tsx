import { useEffect, useState, type FormEvent } from "react";
import { open as openDialog } from "@tauri-apps/plugin-dialog";
import { api } from "../core/api";
import {
  createArgsFromImportedFont,
  defaultWorkingCopyName,
  normalizeImportedFont,
} from "../core/fontImport";
import type { ImportedFontData, ProjectHandle } from "../core/types";
import { Icon } from "./icons";
import { useFocusTrap } from "./components";

interface Props {
  open: boolean;
  onClose: () => void;
  onCreated: (handle: ProjectHandle) => void;
  onNotice: (text: string, kind?: "ok" | "error") => void;
}

function parentDirectory(path: string): string {
  const normalized = path.replace(/\\/g, "/");
  const index = normalized.lastIndexOf("/");
  return index > 0 ? normalized.slice(0, index) : "";
}

/** Local OTF/TTF -> protected editable .afsp working copy. */
export default function FontImportDialog({ open, onClose, onCreated, onNotice }: Props) {
  const [fontPath, setFontPath] = useState("");
  const [data, setData] = useState<ImportedFontData | null>(null);
  const [name, setName] = useState("");
  const [parent, setParent] = useState("");
  const [scanning, setScanning] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const trapRef = useFocusTrap(open);

  useEffect(() => {
    if (!open) return;
    setFontPath("");
    setData(null);
    setName("");
    setParent("");
    setError("");
    setScanning(false);
    setBusy(false);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape" && !busy && !scanning) onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, scanning, onClose]);

  if (!open) return null;

  async function chooseFont() {
    setError("");
    try {
      const selected = await openDialog({
        filters: [{ name: "خطوط TrueType / OpenType", extensions: ["ttf", "otf"] }],
        multiple: false,
        title: "اختر ملف خط محلي",
      });
      if (typeof selected !== "string") return;
      setFontPath(selected);
      setParent((current) => current || parentDirectory(selected));
      setScanning(true);
      setData(null);
      const result = await api.importFont(selected);
      const imported = normalizeImportedFont(result);
      if (!imported) throw new Error("لم يتمكن المحرك من قراءة هذا الخط.");
      setData(imported);
      setName((current) => current || defaultWorkingCopyName(imported));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
      setData(null);
    } finally {
      setScanning(false);
    }
  }

  async function chooseParent() {
    try {
      const selected = await openDialog({
        directory: true,
        multiple: false,
        title: "اختر المجلد الذي سيحتوي نسخة العمل",
      });
      if (typeof selected === "string") setParent(selected);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data || !name.trim() || !parent.trim()) return;
    setBusy(true);
    setError("");
    try {
      const handle = await api.createProjectFromFont(
        createArgsFromImportedFont(data, parent, name),
      );
      onCreated(handle);
      onNotice("تم إنشاء نسخة عمل قابلة للتحرير؛ الخط الأصلي لم يُعدّل.", "ok");
      onClose();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" onPointerDown={onClose}>
      <div
        ref={trapRef}
        className="modal-card font-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="font-import-title"
        onPointerDown={(event) => event.stopPropagation()}
      >
        <header className="modal-head">
          <span className="modal-icon"><Icon name="ufo" size={20} /></span>
          <div>
            <h2 id="font-import-title">فتح خط محلي كنسخة عمل</h2>
            <p className="hint">اقرأ خط TTF أو OTF محلياً وأنشئ مشروعاً جديداً قابلاً للتحرير.</p>
          </div>
          <button
            type="button"
            className="icon-btn has-tip"
            data-tip="إغلاق"
            aria-label="إغلاق"
            onClick={onClose}
          >
            <Icon name="close" size={16} />
          </button>
        </header>

        <div className="font-import-guard" role="note">
          <Icon name="lock" size={15} />
          <span>
            الملف الأصلي للخط لا يُفتح للكتابة. تُحفظ كل التعديلات في نسخة العمل بصيغة .afsp،
            ويُمنع الحفظ إذا تغيّرت بصمة الخط المصدر.
          </span>
        </div>

        <form onSubmit={(event) => void submit(event)}>
          <div className="form-stack">
            <button type="button" className="ui-button" onClick={() => void chooseFont()} disabled={scanning || busy}>
              <Icon name="folderOpen" size={14} /> {fontPath ? "تغيير ملف الخط" : "اختيار خط TTF أو OTF"}
            </button>
            {fontPath ? <code className="path" dir="ltr">{fontPath}</code> : null}
            {scanning ? <p role="status">جارٍ قراءة محارف الخط محلياً…</p> : null}

            {data ? (
              <dl className="font-import-summary">
                <div><dt>العائلة</dt><dd>{data.familyName}</dd></div>
                <div><dt>النمط</dt><dd>{data.styleName}</dd></div>
                <div><dt>المحارف</dt><dd>{data.glyphs.length}</dd></div>
                <div><dt>الوحدة</dt><dd dir="ltr">{data.upm} UPM</dd></div>
              </dl>
            ) : null}

            <label htmlFor="fi-name">اسم نسخة العمل</label>
            <input
              id="fi-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="مثال: خط الربيع نسخة عمل"
              required
              disabled={!data || busy}
            />

            <label htmlFor="fi-parent">مجلد الحفظ</label>
            <div className="font-import-parent">
              <input
                id="fi-parent"
                value={parent}
                onChange={(event) => setParent(event.target.value)}
                placeholder="اختر مجلداً محلياً"
                dir="ltr"
                required
                disabled={!data || busy}
              />
              <button type="button" className="ui-button" onClick={() => void chooseParent()} disabled={!data || busy}>
                تصفح
              </button>
            </div>

            {data && data.warnings.length > 0 ? (
              <ul className="font-import-warnings">
                {data.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
              </ul>
            ) : null}
          </div>

          {error ? <p className="font-import-error" role="alert">{error}</p> : null}

          <div className="modal-actions">
            <button type="button" onClick={onClose} disabled={busy}>إلغاء</button>
            <button type="submit" className="primary" disabled={!data || !name.trim() || !parent.trim() || busy}>
              {busy ? "جارٍ الإنشاء…" : "إنشاء نسخة العمل"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
