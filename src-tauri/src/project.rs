use std::collections::HashSet;
use std::fs;
use std::io::{self, Read};
use std::path::{Path, PathBuf};

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::contracts::{
    now_iso, BuildRecord, Project, ProjectHandle, ShapingOptions, SCHEMA_VERSION,
};
use crate::inventory::generate_slots;

pub(crate) fn safe_name(name: &str) -> Result<String, String> {
    let trimmed = name.trim();
    if trimmed.is_empty() {
        return Err("اسم المشروع لا يمكن أن يكون فارغاً.".into());
    }
    if trimmed.chars().any(|c| "\\/:*?\"<>|".contains(c)) {
        return Err("اسم المشروع يحتوي على حرف غير مسموح في اسم المجلد.".into());
    }
    Ok(trimmed.to_string())
}

fn project_file(root: &Path) -> PathBuf {
    root.join("project.json")
}

fn source_lock_file(root: &Path) -> PathBuf {
    root.join("source-lock.json")
}

/// Side-car written by the font-import flow. It is deliberately outside the
/// `.afsp` schema: no field is added to `project.json`.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SourceLock {
    pub source_path: String,
    pub fingerprint: String,
    pub created_at: String,
}

pub(crate) fn sha256_file(path: &Path) -> Result<String, String> {
    let mut file =
        fs::File::open(path).map_err(|e| format!("تعذّر فتح الخط المصدر للتحقق من البصمة: {e}"))?;
    let mut hasher = Sha256::new();
    let mut buffer = [0u8; 64 * 1024];
    loop {
        let read = file
            .read(&mut buffer)
            .map_err(|e| format!("تعذّر حساب بصمة الخط المصدر: {e}"))?;
        if read == 0 {
            break;
        }
        hasher.update(&buffer[..read]);
    }
    Ok(format!("sha256:{:x}", hasher.finalize()))
}

pub(crate) fn write_source_lock(
    root: &Path,
    source_path: &str,
    fingerprint: &str,
) -> Result<(), String> {
    let lock = SourceLock {
        source_path: source_path.to_string(),
        fingerprint: fingerprint.to_string(),
        created_at: now_iso(),
    };
    let serialized = serde_json::to_string_pretty(&lock)
        .map_err(|e| format!("تعذّر تسلسل قفل الخط المصدر: {e}"))?;
    fs::write(source_lock_file(root), serialized)
        .map_err(|e| format!("تعذّر كتابة قفل الخط المصدر: {e}"))
}

/// Every write path goes through this check. It refuses to touch a project
/// created from a local font when that font was changed, moved into the
/// project, or used directly as a write target.
pub(crate) fn verify_source_lock(root: &Path) -> Result<(), String> {
    let raw = match fs::read_to_string(source_lock_file(root)) {
        Ok(value) => value,
        Err(_) => return Ok(()),
    };
    let lock: SourceLock =
        serde_json::from_str(&raw).map_err(|e| format!("قفل الخط المصدر غير صالح: {e}"))?;
    let source = PathBuf::from(&lock.source_path);
    if !source.is_file() {
        return Err("الخط المصدر غير متاح؛ لا يمكن الحفظ قبل استعادته في مساره الأصلي.".into());
    }
    let source_canonical = source
        .canonicalize()
        .map_err(|e| format!("تعذّر التحقق من مسار الخط المصدر: {e}"))?;
    let root_canonical = root
        .canonicalize()
        .map_err(|e| format!("تعذّر التحقق من مسار المشروع: {e}"))?;
    if source_canonical == root_canonical || source_canonical.starts_with(&root_canonical) {
        return Err("لا يمكن الحفظ داخل ملف الخط المصدر أو استبداله.".into());
    }
    if project_file(&root_canonical) == source_canonical {
        return Err("لا يمكن كتابة بيانات المشروع فوق ملف الخط المصدر.".into());
    }
    let actual = sha256_file(&source_canonical)?;
    if actual != lock.fingerprint {
        return Err("تغيّرت بصمة الخط المصدر بعد الاستيراد؛ الحفظ ممنوع لحماية الملف الأصلي.".into());
    }
    Ok(())
}

fn normalize_root(path: String) -> Result<PathBuf, String> {
    let mut root = PathBuf::from(path);
    if root.is_file() {
        root = root
            .parent()
            .ok_or_else(|| "مسار المشروع غير صالح.".to_string())?
            .to_path_buf();
    }
    if !root.is_dir() {
        return Err("مجلد المشروع غير موجود.".into());
    }
    Ok(root)
}

fn copy_tree(source: &Path, destination: &Path) -> io::Result<()> {
    fs::create_dir_all(destination)?;
    for entry in fs::read_dir(source)? {
        let entry = entry?;
        let name = entry.file_name();
        if name == "backups" {
            continue;
        }
        let target = destination.join(name);
        if entry.file_type()?.is_dir() {
            copy_tree(&entry.path(), &target)?;
        } else {
            if let Some(parent) = target.parent() {
                fs::create_dir_all(parent)?;
            }
            fs::copy(entry.path(), target)?;
        }
    }
    Ok(())
}

pub(crate) fn write_project(root: &Path, project: &Project) -> Result<(), String> {
    verify_source_lock(root)?;
    let destination = project_file(root);
    let temporary = root.join("project.json.tmp");
    let serialized =
        serde_json::to_string_pretty(project).map_err(|e| format!("تعذّر تسلسل المشروع: {e}"))?;
    fs::write(&temporary, serialized).map_err(|e| format!("تعذّر كتابة الملف المؤقت: {e}"))?;
    if destination.exists() {
        fs::remove_file(&destination).map_err(|e| format!("تعذّر استبدال الملف السابق: {e}"))?;
    }
    fs::rename(&temporary, &destination).map_err(|e| format!("تعذّر حفظ المشروع: {e}"))?;
    Ok(())
}

fn code_point_of(unicode: &str) -> Option<u32> {
    let hex = unicode.strip_prefix("U+")?;
    if !(4..=6).contains(&hex.len()) || !hex.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return None;
    }
    let value = u32::from_str_radix(hex, 16).ok()?;
    if value > 0x10FFFF || (0xD800..=0xDFFF).contains(&value) {
        return None;
    }
    Some(value)
}

fn arabic_first(cp: u32) -> (u8, u32) {
    let core = (0x0621..=0x064A).contains(&cp);
    let arabic = (0x0600..=0x06FF).contains(&cp)
        || (0x0750..=0x077F).contains(&cp)
        || (0x08A0..=0x08FF).contains(&cp)
        || (0xFB50..=0xFDFF).contains(&cp)
        || (0xFE70..=0xFEFF).contains(&cp);
    (
        if core {
            0
        } else if arabic {
            1
        } else {
            2
        },
        cp,
    )
}

/// Older working copies were built from every internal font record, so they
/// opened on `.notdef`/`glyphNNNNN` slots with no Unicode — shown as '?' in the
/// inventory. Repair them on read so no schema change or new field is needed.
fn repair_legacy_font_import(project: &mut Project) -> usize {
    let before = project.glyph_slots.len();
    let mut seen = HashSet::new();
    project.glyph_slots.retain(|slot| {
        let from_font = slot
            .import
            .as_ref()
            .map(|info| info.mode == "font_import")
            .unwrap_or(false);
        if !from_font {
            return true;
        }
        code_point_of(&slot.unicode)
            .map(|cp| seen.insert(cp))
            .unwrap_or(false)
    });
    let all_from_font = project.glyph_slots.iter().all(|slot| {
        slot.import
            .as_ref()
            .map(|info| info.mode == "font_import")
            .unwrap_or(false)
    });
    if all_from_font {
        project.glyph_slots.sort_by(|left, right| {
            let a = code_point_of(&left.unicode)
                .map(arabic_first)
                .unwrap_or((3, 0));
            let b = code_point_of(&right.unicode)
                .map(arabic_first)
                .unwrap_or((3, 0));
            a.cmp(&b).then_with(|| left.slot_id.cmp(&right.slot_id))
        });
    }
    before - project.glyph_slots.len()
}

pub(crate) fn read_project(root: &Path) -> Result<(Project, Vec<String>), String> {
    let file = project_file(root);
    let raw = fs::read_to_string(&file).map_err(|e| format!("تعذّر قراءة المشروع: {e}"))?;
    let mut project: Project =
        serde_json::from_str(&raw).map_err(|e| format!("ملف المشروع غير صالح: {e}"))?;
    let family = project
        .schema_version
        .split('.')
        .take(2)
        .collect::<Vec<_>>()
        .join(".");
    if family != "0.1" {
        return Err(format!(
            "إصدار المشروع {} غير مدعوم في هذه النسخة.",
            project.schema_version
        ));
    }
    let mut notes = if project.schema_version == SCHEMA_VERSION {
        Vec::new()
    } else {
        vec![format!(
            "سيتم ترقية مخطط المشروع من {} إلى {} عند الحفظ.",
            project.schema_version, SCHEMA_VERSION
        )]
    };
    let repaired = repair_legacy_font_import(&mut project);
    if repaired > 0 {
        notes.push(format!(
            "تم تنظيف {repaired} سجلاً داخلياً غير معيّن Unicode من نسخة الخط؛ تظهر الحروف المعيّنة فقط."
        ));
    }
    Ok((project, notes))
}

/// Compact, read-only metadata used by the Home screen's local project registry.
/// It never writes to the project and adds no field to the .afsp schema.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ProjectSummary {
    pub path: String,
    pub project_id: String,
    pub name: String,
    pub family: String,
    pub style: String,
    pub upm: u32,
    pub updated_at: String,
    pub slots: usize,
    pub ready: usize,
    pub review: usize,
    pub imported: usize,
    pub builds: usize,
    pub available: bool,
}

fn unavailable_summary(path: String) -> ProjectSummary {
    ProjectSummary {
        path,
        project_id: String::new(),
        name: String::new(),
        family: String::new(),
        style: String::new(),
        upm: 1000,
        updated_at: String::new(),
        slots: 0,
        ready: 0,
        review: 0,
        imported: 0,
        builds: 0,
        available: false,
    }
}

/// Reads each requested project once to refresh the Home registry. Missing or
/// unreadable folders are returned as unavailable so the UI can offer removal
/// without touching files on disk.
#[tauri::command]
pub fn project_summaries(paths: Vec<String>) -> Vec<ProjectSummary> {
    paths
        .into_iter()
        .map(|raw| {
            let root = match normalize_root(raw.clone()) {
                Ok(root) => root,
                Err(_) => return unavailable_summary(raw),
            };
            let (project, _) = match read_project(&root) {
                Ok(value) => value,
                Err(_) => return unavailable_summary(raw),
            };
            let folder = root
                .file_name()
                .map(|name| name.to_string_lossy().into_owned())
                .unwrap_or_else(|| raw.clone());
            let name = folder.strip_suffix(".afsp").unwrap_or(&folder).to_string();
            let ready = project
                .glyph_slots
                .iter()
                .filter(|slot| slot.status == "ready")
                .count();
            let review = project
                .glyph_slots
                .iter()
                .filter(|slot| slot.status == "needs-review")
                .count();
            let imported = project
                .glyph_slots
                .iter()
                .filter(|slot| slot.import.is_some())
                .count();
            ProjectSummary {
                path: raw,
                project_id: project.project_id,
                name,
                family: project.font.family_name,
                style: project.font.style_name,
                upm: project.font.units_per_em,
                updated_at: project.updated_at,
                slots: project.glyph_slots.len(),
                ready,
                review,
                imported,
                builds: project.builds.len(),
                available: true,
            }
        })
        .collect()
}

pub(crate) fn create_project_dirs(root: &Path) -> Result<(), String> {
    for folder in ["glyphs", "normalized", "previews", "reports", "output"] {
        fs::create_dir_all(root.join(folder))
            .map_err(|e| format!("تعذّر إنشاء بنية المشروع: {e}"))?;
    }
    Ok(())
}

#[tauri::command]
pub fn create_project(
    parent: String,
    name: String,
    family: String,
    style: String,
    upm: u32,
) -> Result<ProjectHandle, String> {
    let parent = PathBuf::from(parent);
    if !parent.is_dir() {
        return Err("المجلد المحدد غير موجود.".into());
    }
    let root = parent.join(format!("{}.afsp", safe_name(&name)?));
    if root.exists() {
        return Err("يوجد مشروع بهذا الاسم في المجلد المحدد.".into());
    }
    create_project_dirs(&root)?;
    let mut project = Project::new(&name, &family, &style, upm);
    project.glyph_slots = generate_slots(project.font.units_per_em)?;
    write_project(&root, &project)?;
    Ok(ProjectHandle {
        path: root.to_string_lossy().into_owned(),
        project,
        migration_notes: Vec::new(),
    })
}

#[tauri::command]
pub fn open_project(path: String) -> Result<ProjectHandle, String> {
    let mut root = PathBuf::from(path);
    if root.is_file() {
        root = root
            .parent()
            .ok_or_else(|| "مسار المشروع غير صالح.".to_string())?
            .to_path_buf();
    }
    if !root.is_dir() {
        return Err("مجلد المشروع غير موجود.".into());
    }
    let (mut project, migration_notes) = read_project(&root)?;
    if !migration_notes.is_empty() {
        project.schema_version = SCHEMA_VERSION.into();
        project.updated_at = now_iso();
        // A moved or changed source font must not prevent opening the working
        // copy; the in-memory repair still applies, only persistence is skipped.
        if verify_source_lock(&root).is_ok() {
            write_project(&root, &project)?;
        }
    }
    Ok(ProjectHandle {
        path: root.to_string_lossy().into_owned(),
        project,
        migration_notes,
    })
}

#[tauri::command]
pub fn save_project(path: String, project: Project) -> Result<(), String> {
    let mut root = PathBuf::from(path);
    if root.is_file() {
        root = root
            .parent()
            .ok_or_else(|| "مسار المشروع غير صالح.".to_string())?
            .to_path_buf();
    }
    if !root.is_dir() {
        return Err("مجلد المشروع غير موجود.".into());
    }
    let mut project = project;
    project.schema_version = SCHEMA_VERSION.into();
    project.updated_at = now_iso();
    write_project(&root, &project)
}

#[tauri::command]
pub fn set_shaping_options(
    path: String,
    options: ShapingOptions,
) -> Result<ShapingOptions, String> {
    let root = normalize_root(path)?;
    let (mut project, _) = read_project(&root)?;
    project.shaping = options.clone();
    write_project(&root, &project)?;
    Ok(options)
}

#[tauri::command]
pub fn record_build(path: String, record: BuildRecord) -> Result<Vec<BuildRecord>, String> {
    if record.build_id.trim().is_empty() {
        return Err("معرّف البناء فارغ.".into());
    }
    let root = normalize_root(path)?;
    let (mut project, _) = read_project(&root)?;
    project
        .builds
        .retain(|existing| existing.build_id != record.build_id);
    project.builds.insert(0, record);
    project.builds.truncate(20);
    write_project(&root, &project)?;
    Ok(project.builds)
}

#[tauri::command]
pub fn backup_project(path: String) -> Result<String, String> {
    let root = normalize_root(path)?;
    let stamp = Utc::now().format("%Y%m%dT%H%M%S").to_string();
    let destination = root.join("backups").join(format!("backup-{stamp}"));
    if destination.exists() {
        return Err("توجد نسخة احتياطية بهذا الوقت مسبقاً.".into());
    }
    copy_tree(&root, &destination).map_err(|e| format!("تعذّر إنشاء النسخة الاحتياطية: {e}"))?;
    Ok(destination.to_string_lossy().into_owned())
}

#[tauri::command]
pub fn restore_project(path: String, backup: String) -> Result<ProjectHandle, String> {
    let root = normalize_root(path)?;
    verify_source_lock(&root)?;
    let source = PathBuf::from(backup);
    if !source.join("project.json").is_file() {
        return Err("المجلد المحدد ليس نسخة احتياطية صالحة.".into());
    }
    copy_tree(&source, &root).map_err(|e| format!("تعذّر استعادة النسخة الاحتياطية: {e}"))?;
    open_project(root.to_string_lossy().into_owned())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contracts::{GlyphSlot, ImportInfo};

    fn temp_parent() -> PathBuf {
        let path = std::env::temp_dir().join(format!(
            "fontype-project-test-{}-{}",
            std::process::id(),
            chrono::Utc::now().timestamp_nanos_opt().unwrap_or_default()
        ));
        fs::create_dir_all(&path).unwrap();
        path
    }

    #[test]
    fn create_save_and_reopen_roundtrip() {
        let parent = temp_parent();
        let handle = create_project(
            parent.to_string_lossy().into_owned(),
            "خط الاختبار".into(),
            "Test Family".into(),
            "Regular".into(),
            1000,
        )
        .unwrap();
        assert!(project_file(Path::new(&handle.path)).is_file());
        assert_eq!(handle.project.font.units_per_em, 1000);

        let mut project = handle.project.clone();
        project.font.family_name = "خط الاختبار الجديد".into();
        project.font.style_name = "عريض".into();
        project.font.designer = "مصمم الاختبار".into();
        save_project(handle.path.clone(), project).unwrap();

        let reopened = open_project(handle.path.clone()).unwrap();
        assert_eq!(reopened.project.font.family_name, "خط الاختبار الجديد");
        assert_eq!(reopened.project.font.style_name, "عريض");
        assert_eq!(reopened.project.font.designer, "مصمم الاختبار");
        assert_eq!(reopened.project.schema_version, SCHEMA_VERSION);
        fs::remove_dir_all(&parent).unwrap();
    }

    #[test]
    fn bundled_sample_project_loads() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("samples")
            .join("sample-alef.afsp");
        let (project, notes) = read_project(&root).unwrap();
        assert!(notes.is_empty());
        assert_eq!(project.schema_version, SCHEMA_VERSION);
        assert_eq!(project.glyph_slots.len(), 1);
        let slot = &project.glyph_slots[0];
        assert_eq!(slot.slot_id, "alef.isolated");
        assert_eq!(slot.status, "ready");
        let import = slot.import.as_ref().unwrap();
        assert_eq!(import.contours, 1);
        assert!(import.preview_path.starts_with("M273.75"));
        assert!(root.join(slot.original_svg.clone().unwrap()).is_file());
    }

    #[test]
    fn invalid_project_name_is_rejected() {
        let parent = temp_parent();
        let result = create_project(
            parent.to_string_lossy().into_owned(),
            "invalid/name".into(),
            String::new(),
            String::new(),
            1000,
        );
        assert!(result.is_err());
        fs::remove_dir_all(&parent).unwrap();
    }

    #[test]
    fn opening_legacy_font_copy_drops_unmapped_records_and_orders_arabic_first() {
        let parent = temp_parent();
        let mut project = Project::new("Legacy", "Legacy", "Regular", 1000);
        let slot = |id: &str, unicode: &str| GlyphSlot {
            slot_id: id.into(),
            character_name: unicode.into(),
            unicode: unicode.into(),
            glyph_name: id.into(),
            import: Some(ImportInfo {
                mode: "font_import".into(),
                ..ImportInfo::default()
            }),
            ..GlyphSlot::default()
        };
        project.glyph_slots = vec![
            slot("notdef", ""),
            slot("A", "U+0041"),
            slot("beh", "U+0628"),
            slot("hidden", ""),
            slot("A-alt", "U+0041"),
            slot("alef", "U+0627"),
        ];
        let root = parent.join("legacy.afsp");
        create_project_dirs(&root).unwrap();
        write_project(&root, &project).unwrap();

        let handle = open_project(root.to_string_lossy().into_owned()).unwrap();
        let ids: Vec<&str> = handle
            .project
            .glyph_slots
            .iter()
            .map(|slot| slot.slot_id.as_str())
            .collect();
        assert_eq!(ids, vec!["alef", "beh", "A"]);
        assert!(handle
            .migration_notes
            .iter()
            .any(|note| note.contains("تنظيف")));
        let (reopened, notes) = read_project(&root).unwrap();
        assert_eq!(reopened.glyph_slots.len(), 3);
        assert!(notes.is_empty());
        fs::remove_dir_all(&parent).unwrap();
    }

    #[test]
    fn shaping_options_build_records_and_backup_roundtrip() {
        let parent = temp_parent();
        let handle = create_project(
            parent.to_string_lossy().into_owned(),
            "BuildTest".into(),
            "Build Family".into(),
            "Regular".into(),
            1000,
        )
        .unwrap();

        let options = set_shaping_options(
            handle.path.clone(),
            ShapingOptions {
                lam_alef_ligatures: true,
                mark_positioning: true,
                cursive_positioning: true,
            },
        )
        .unwrap();
        assert!(options.lam_alef_ligatures);
        assert_eq!(
            open_project(handle.path.clone())
                .unwrap()
                .project
                .shaping
                .lam_alef_ligatures,
            true
        );

        let record = BuildRecord {
            build_id: "build-test-1".into(),
            timestamp: now_iso(),
            app_version: "0.5.0".into(),
            result: "success".into(),
            project_hash: "sha256:test".into(),
            ..BuildRecord::default()
        };
        let builds = record_build(handle.path.clone(), record).unwrap();
        assert_eq!(builds.len(), 1);
        assert_eq!(builds[0].build_id, "build-test-1");

        let backup = backup_project(handle.path.clone()).unwrap();
        assert!(Path::new(&backup).join("project.json").is_file());

        let mut project = open_project(handle.path.clone()).unwrap().project;
        project.font.designer = "changed".into();
        save_project(handle.path.clone(), project).unwrap();
        let restored = restore_project(handle.path.clone(), backup).unwrap();
        assert_ne!(restored.project.font.designer, "changed");
        assert_eq!(restored.project.builds.len(), 1);

        fs::remove_dir_all(&parent).unwrap();
    }

    #[test]
    fn project_summaries_refresh_metadata_and_flag_missing_projects() {
        let parent = temp_parent();
        let handle = create_project(
            parent.to_string_lossy().into_owned(),
            "خط الملخص".into(),
            "Summary Family".into(),
            "Regular".into(),
            1000,
        )
        .unwrap();
        let missing = parent.join("missing.afsp").to_string_lossy().into_owned();

        let summaries = project_summaries(vec![handle.path.clone(), missing.clone()]);
        assert_eq!(summaries.len(), 2);
        assert!(summaries[0].available);
        assert_eq!(summaries[0].name, "خط الملخص");
        assert_eq!(summaries[0].family, "Summary Family");
        assert_eq!(summaries[0].upm, 1000);
        assert!(summaries[0].slots > 0);
        assert!(!summaries[1].available);

        let mut project = handle.project.clone();
        if let Some(slot) = project.glyph_slots.first_mut() {
            slot.status = "ready".into();
        }
        save_project(handle.path.clone(), project).unwrap();
        let refreshed = project_summaries(vec![handle.path.clone()]);
        assert_eq!(refreshed[0].ready, 1);

        fs::remove_dir_all(&parent).unwrap();
    }
}
