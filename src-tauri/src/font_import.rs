use std::collections::HashSet;
use std::path::PathBuf;

use serde::Deserialize;

use crate::contracts::{
    now_iso, Anchor, GlyphSlot, ImportInfo, Placement, Project, ProjectHandle, SlotMetrics,
    ValidationFinding,
};
use crate::project::{
    create_project_dirs, safe_name, sha256_file, write_project, write_source_lock,
};

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportedAnchor {
    name: String,
    #[serde(rename = "class", default)]
    anchor_class: String,
    #[serde(default)]
    x: f64,
    #[serde(default)]
    y: f64,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportedGlyph {
    slot_id: String,
    character_name: String,
    unicode: String,
    glyph_name: String,
    form: String,
    joining_type: String,
    group: String,
    #[serde(default)]
    mark_class: Option<String>,
    advance_width: f64,
    left_side_bearing: f64,
    right_side_bearing: f64,
    preview_path: String,
    bounds: [f64; 4],
    contours: u32,
    segments: u32,
    #[serde(default)]
    anchors: Vec<ImportedAnchor>,
    #[serde(default)]
    findings: Vec<ValidationFinding>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ImportedMetrics {
    ascender: f64,
    descender: f64,
}

/// Creates a new editable `.afsp` working copy from glyphs read by the local
/// Python engine. The source font is only hashed; it is never opened for write.
#[tauri::command]
pub fn create_project_from_font(
    parent: String,
    name: String,
    source_path: String,
    fingerprint: String,
    family_name: String,
    style_name: String,
    upm: u32,
    metrics: ImportedMetrics,
    glyphs: Vec<ImportedGlyph>,
    warnings: Option<Vec<String>>,
) -> Result<ProjectHandle, String> {
    let parent = PathBuf::from(parent);
    if !parent.is_dir() {
        return Err("المجلد المحدد غير موجود.".into());
    }
    if upm != 1000 && upm != 2048 {
        return Err("وحدة قياس المشروع يجب أن تكون 1000 أو 2048.".into());
    }
    if glyphs.is_empty() {
        return Err("لم يتم العثور على محارف قابلة للاستيراد في الخط.".into());
    }

    let source = PathBuf::from(&source_path);
    if !source.is_file() {
        return Err("ملف الخط المصدر غير موجود.".into());
    }
    if !fingerprint.starts_with("sha256:") {
        return Err("بصمة الخط المصدر غير صالحة.".into());
    }
    let actual = sha256_file(&source)?;
    if actual != fingerprint {
        return Err("تغيّرت بصمة الخط المصدر أثناء الاستيراد؛ أعد فحص الملف قبل المتابعة.".into());
    }

    let root = parent.join(format!("{}.afsp", safe_name(&name)?));
    if root.exists() {
        return Err("يوجد مشروع بهذا الاسم في المجلد المحدد.".into());
    }

    let mut seen_slots = HashSet::new();
    let mut seen_names = HashSet::new();
    for glyph in &glyphs {
        if glyph.slot_id.trim().is_empty() || glyph.glyph_name.trim().is_empty() {
            return Err("معرّف أو اسم حرف مفقود في بيانات الاستيراد.".into());
        }
        if !seen_slots.insert(glyph.slot_id.clone()) {
            return Err(format!("معرّف خانة مكرر: {}", glyph.slot_id));
        }
        if !seen_names.insert(glyph.glyph_name.clone()) {
            return Err(format!("اسم حرف مكرر: {}", glyph.glyph_name));
        }
    }

    create_project_dirs(&root)?;
    let mut project = Project::new(&name, &family_name, &style_name, upm);
    project.metrics.ascender = metrics.ascender.round() as i32;
    project.metrics.descender = metrics.descender.round() as i32;

    let imported_at = now_iso();
    project.glyph_slots = glyphs
        .into_iter()
        .map(|glyph| {
            let mut findings = glyph.findings;
            for finding in &mut findings {
                if finding.slot_id.is_empty() {
                    finding.slot_id = glyph.slot_id.clone();
                }
            }
            let anchors = glyph
                .anchors
                .into_iter()
                .enumerate()
                .map(|(index, anchor)| Anchor {
                    anchor_id: format!("{}-{}", glyph.slot_id, index),
                    name: anchor.name,
                    class: anchor.anchor_class,
                    x: anchor.x,
                    y: anchor.y,
                    scope: "glyph".into(),
                    locked: false,
                    geometry_key: None,
                    needs_review: false,
                    review_note: String::new(),
                })
                .collect();
            GlyphSlot {
                slot_id: glyph.slot_id,
                character_name: glyph.character_name,
                unicode: glyph.unicode,
                glyph_name: glyph.glyph_name,
                form: glyph.form,
                joining_type: glyph.joining_type,
                group: glyph.group,
                mark_class: glyph.mark_class,
                required: false,
                original_svg: None,
                source_revisions: Vec::new(),
                import: Some(ImportInfo {
                    mode: "font_import".into(),
                    view_box: [0.0, 0.0, upm as f64, upm as f64],
                    source_width: upm as f64,
                    source_height: upm as f64,
                    scale: 1.0,
                    matrix: [1.0, 0.0, 0.0, 1.0, 0.0, 0.0],
                    source_file_name: source_path.clone(),
                    content_hash: fingerprint.clone(),
                    imported_at: imported_at.clone(),
                    contours: glyph.contours,
                    segments: glyph.segments,
                    bounds: glyph.bounds,
                    findings: findings.clone(),
                    preview_path: glyph.preview_path,
                }),
                placement: Placement::default(),
                metrics: SlotMetrics {
                    advance_width: glyph.advance_width,
                    left_side_bearing: glyph.left_side_bearing,
                    right_side_bearing: glyph.right_side_bearing,
                },
                anchors,
                status: "imported".into(),
                approved_at: None,
                validation: findings,
            }
        })
        .collect();

    write_project(&root, &project)?;
    write_source_lock(&root, &source_path, &fingerprint)?;

    let mut notes = warnings.unwrap_or_default();
    notes.push("الخط المصدر محمي: لا يمكن الحفظ عليه، وتُحفظ التعديلات في نسخة العمل هذه.".into());
    Ok(ProjectHandle {
        path: root.to_string_lossy().into_owned(),
        project,
        migration_notes: notes,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::project::{open_project, save_project};
    use std::fs;

    fn sample_glyph(slot_id: &str, glyph_name: &str) -> ImportedGlyph {
        ImportedGlyph {
            slot_id: slot_id.into(),
            character_name: "U+0628".into(),
            unicode: "U+0628".into(),
            glyph_name: glyph_name.into(),
            form: "base".into(),
            joining_type: "U".into(),
            group: "letters".into(),
            mark_class: None,
            advance_width: 600.0,
            left_side_bearing: 0.0,
            right_side_bearing: 100.0,
            preview_path: "M10 0 H500 V600 H10 Z".into(),
            bounds: [10.0, 0.0, 500.0, 600.0],
            contours: 1,
            segments: 4,
            anchors: Vec::new(),
            findings: Vec::new(),
        }
    }

    fn temp_parent() -> PathBuf {
        let path = std::env::temp_dir().join(format!(
            "fontype-font-import-test-{}-{}",
            std::process::id(),
            chrono::Utc::now().timestamp_nanos_opt().unwrap_or_default()
        ));
        fs::create_dir_all(&path).unwrap();
        path
    }

    #[test]
    fn creates_editable_copy_and_blocks_source_changes() {
        let parent = temp_parent();
        let source = parent.join("sample.ttf");
        fs::write(&source, b"fontype-source-bytes").unwrap();
        let fingerprint = sha256_file(&source).unwrap();

        let handle = create_project_from_font(
            parent.to_string_lossy().into_owned(),
            "نسخة خط محلي".into(),
            source.to_string_lossy().into_owned(),
            fingerprint.clone(),
            "خط محلي".into(),
            "Regular".into(),
            1000,
            ImportedMetrics {
                ascender: 800.0,
                descender: -200.0,
            },
            vec![sample_glyph("font-beh", "beh")],
            Some(vec!["تنبيه تجريبي".into()]),
        )
        .unwrap();

        assert_eq!(handle.project.glyph_slots.len(), 1);
        assert_eq!(handle.project.glyph_slots[0].status, "imported");
        assert_eq!(
            handle.project.glyph_slots[0]
                .import
                .as_ref()
                .unwrap()
                .content_hash,
            fingerprint
        );
        assert!(PathBuf::from(&handle.path)
            .join("source-lock.json")
            .is_file());

        let mut project = handle.project.clone();
        project.font.designer = "تعديل محلي".into();
        save_project(handle.path.clone(), project).unwrap();
        assert_eq!(
            open_project(handle.path.clone())
                .unwrap()
                .project
                .font
                .designer,
            "تعديل محلي"
        );

        fs::write(&source, b"modified-source-bytes").unwrap();
        let project = open_project(handle.path.clone()).unwrap().project;
        assert!(save_project(handle.path.clone(), project).is_err());

        fs::remove_dir_all(&parent).unwrap();
    }

    #[test]
    fn rejects_stale_fingerprint_before_creating_project() {
        let parent = temp_parent();
        let source = parent.join("sample.otf");
        fs::write(&source, b"stable-font").unwrap();

        let result = create_project_from_font(
            parent.to_string_lossy().into_owned(),
            "نسخة فاشلة".into(),
            source.to_string_lossy().into_owned(),
            "sha256:deadbeef".into(),
            "خط".into(),
            "Regular".into(),
            1000,
            ImportedMetrics {
                ascender: 800.0,
                descender: -200.0,
            },
            vec![sample_glyph("font-beh", "beh")],
            None,
        );
        assert!(result.is_err());
        assert!(!parent.join("نسخة فاشلة.afsp").exists());
        fs::remove_dir_all(&parent).unwrap();
    }
}
