#!/usr/bin/env node
// Convert docs/rbi-free-ai-conformance.md → CISO/regulator-ready DOCX.
// Title page + TOC + heading hierarchy + tables + code blocks (monospace) + footer page #.

const fs = require('fs');
const path = require('path');
const { marked } = require('marked');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType,
  Table, TableRow, TableCell, TableOfContents, WidthType, BorderStyle,
  ShadingType, PageBreak, Footer, PageNumber, ExternalHyperlink,
  LevelFormat, PageOrientation,
} = require('docx');

// Usage:
//   node md_to_docx.js <source.md> <output.docx> [--deployment-url <url>]
// Or via env: ACP_DOC_DEPLOY_URL=<url> node md_to_docx.js <src> <out>
//
// The title page shows a "Live deployment" line. By default it reads the
// label "see your install" so the docx is portable to any client. Provide
// --deployment-url or ACP_DOC_DEPLOY_URL to render an explicit endpoint
// (e.g., the ACP team's own demo URL when generating internally).
const args = process.argv.slice(2);
let SRC = null, OUT = null, DEPLOY_URL = process.env.ACP_DOC_DEPLOY_URL || '';
for (let i = 0; i < args.length; i++) {
  if (args[i] === '--deployment-url') { DEPLOY_URL = args[++i] || ''; continue; }
  if (!SRC) SRC = args[i];
  else if (!OUT) OUT = args[i];
}
if (!SRC || !OUT) {
  console.error('Usage: md_to_docx.js <source.md> <output.docx> [--deployment-url <url>]');
  process.exit(1);
}
const DEPLOY_LABEL = DEPLOY_URL || 'Live deployment: see YOUR install (on-prem, your cloud account, or air-gapped). Configure ACP_DASHBOARD_URL.';

const md = fs.readFileSync(SRC, 'utf8');
const tokens = marked.lexer(md);

// ── Style constants ───────────────────────────────────────────────────
const PAGE_W_DXA = 12240;       // US Letter 8.5"
const PAGE_H_DXA = 15840;       // 11"
const MARGIN = 1440;            // 1" margins
const CONTENT_W = PAGE_W_DXA - 2 * MARGIN;   // 9360
const FONT = 'Calibri';
const MONO = 'Consolas';
const COLOR_TITLE = '1F3864';
const COLOR_H1 = '2E5496';
const COLOR_H2 = '2E75B6';
const COLOR_H3 = '404040';
const COLOR_QUOTE = '595959';
const COLOR_CODE_BG = 'F2F2F2';
const COLOR_TABLE_HEAD = '2E5496';
const COLOR_TABLE_HEAD_TXT = 'FFFFFF';
const COLOR_TABLE_ALT = 'F8F9FA';
const BORDER_THIN = { style: BorderStyle.SINGLE, size: 4, color: 'BFBFBF' };
const TABLE_BORDERS = { top: BORDER_THIN, bottom: BORDER_THIN, left: BORDER_THIN, right: BORDER_THIN };

// ── Inline-token rendering (handles bold/italic/code/links inside paragraphs) ──
function inlineTextRuns(tokens, baseStyle = {}) {
  const runs = [];
  for (const t of tokens || []) {
    switch (t.type) {
      case 'text':
        runs.push(new TextRun({ text: t.text, ...baseStyle }));
        break;
      case 'strong':
        runs.push(...inlineTextRuns(t.tokens, { ...baseStyle, bold: true }));
        break;
      case 'em':
        runs.push(...inlineTextRuns(t.tokens, { ...baseStyle, italics: true }));
        break;
      case 'codespan':
        runs.push(new TextRun({
          text: t.text, font: MONO, size: 20,
          shading: { type: ShadingType.CLEAR, fill: COLOR_CODE_BG },
        }));
        break;
      case 'link':
        // Word requires absolute URLs in hyperlinks; relative repo paths
        // (acp-dashboard/db.py etc.) break the .docx. Render relative paths
        // as inline monospace text instead — clearer for a Word reader who
        // won't have a checked-out repo anyway.
        if (/^[a-z]+:\/\//i.test(t.href) || t.href.startsWith('mailto:')) {
          runs.push(new ExternalHyperlink({
            children: [new TextRun({
              text: t.text, color: '0563C1', underline: { color: '0563C1' },
              ...baseStyle,
            })],
            link: t.href,
          }));
        } else {
          // Relative path: emit "text (path)" with the path as code-style.
          runs.push(new TextRun({ text: t.text, ...baseStyle }));
          runs.push(new TextRun({ text: ' (', ...baseStyle }));
          runs.push(new TextRun({
            text: t.href, font: MONO, size: 20,
            shading: { type: ShadingType.CLEAR, fill: COLOR_CODE_BG },
          }));
          runs.push(new TextRun({ text: ')', ...baseStyle }));
        }
        break;
      case 'br':
        runs.push(new TextRun({ text: '', break: 1 }));
        break;
      default:
        if (t.text) runs.push(new TextRun({ text: t.text, ...baseStyle }));
    }
  }
  return runs;
}

// ── Block-token rendering ─────────────────────────────────────────────
function renderBlock(tok, out) {
  switch (tok.type) {
    case 'heading': {
      const levelMap = {
        1: HeadingLevel.HEADING_1,
        2: HeadingLevel.HEADING_2,
        3: HeadingLevel.HEADING_3,
        4: HeadingLevel.HEADING_4,
      };
      out.push(new Paragraph({
        heading: levelMap[tok.depth] || HeadingLevel.HEADING_4,
        children: inlineTextRuns(tok.tokens),
        spacing: { before: tok.depth === 1 ? 360 : 240, after: 120 },
      }));
      break;
    }

    case 'paragraph':
      out.push(new Paragraph({
        children: inlineTextRuns(tok.tokens),
        spacing: { after: 120 },
      }));
      break;

    case 'blockquote': {
      // RBI quoted text — render in italic gray with a left border feel via indent.
      for (const sub of tok.tokens) {
        if (sub.type === 'paragraph') {
          out.push(new Paragraph({
            children: inlineTextRuns(sub.tokens, { italics: true, color: COLOR_QUOTE }),
            indent: { left: 480 },
            spacing: { after: 120 },
            border: { left: { style: BorderStyle.SINGLE, size: 12, color: COLOR_H2, space: 12 } },
          }));
        } else {
          renderBlock(sub, out);
        }
      }
      break;
    }

    case 'code':
      // Code blocks — monospace, light shading, full-width "panel".
      tok.text.split('\n').forEach((line) => {
        out.push(new Paragraph({
          children: [new TextRun({ text: line || ' ', font: MONO, size: 18 })],
          shading: { type: ShadingType.CLEAR, fill: COLOR_CODE_BG },
          spacing: { before: 0, after: 0, line: 240 },
          indent: { left: 240, right: 240 },
        }));
      });
      // Add a small breathing room after the block
      out.push(new Paragraph({ children: [new TextRun('')], spacing: { after: 120 } }));
      break;

    case 'list': {
      const ref = tok.ordered ? 'numbers' : 'bullets';
      tok.items.forEach((item) => {
        // Each list item may have a paragraph and possibly nested blocks.
        const firstPara = item.tokens.find((t) => t.type === 'text' || t.type === 'paragraph');
        const inlineToks = firstPara ? (firstPara.tokens || [firstPara]) : [];
        out.push(new Paragraph({
          numbering: { reference: ref, level: 0 },
          children: inlineTextRuns(inlineToks),
          spacing: { after: 80 },
        }));
        // Render any nested non-paragraph children (e.g., sub-lists, code) right after.
        for (const sub of item.tokens) {
          if (sub === firstPara) continue;
          if (sub.type === 'list' || sub.type === 'code') renderBlock(sub, out);
        }
      });
      break;
    }

    case 'table': {
      const headerCells = tok.header.map((h) =>
        new TableCell({
          borders: TABLE_BORDERS,
          width: { size: Math.floor(CONTENT_W / tok.header.length), type: WidthType.DXA },
          shading: { type: ShadingType.CLEAR, fill: COLOR_TABLE_HEAD },
          margins: { top: 100, bottom: 100, left: 140, right: 140 },
          children: [new Paragraph({
            children: inlineTextRuns(h.tokens, { color: COLOR_TABLE_HEAD_TXT, bold: true, size: 20 }),
          })],
        })
      );
      const rows = [new TableRow({ tableHeader: true, children: headerCells })];
      tok.rows.forEach((row, idx) => {
        const cells = row.map((cell) =>
          new TableCell({
            borders: TABLE_BORDERS,
            width: { size: Math.floor(CONTENT_W / tok.header.length), type: WidthType.DXA },
            shading: idx % 2 === 1 ? { type: ShadingType.CLEAR, fill: COLOR_TABLE_ALT } : undefined,
            margins: { top: 80, bottom: 80, left: 140, right: 140 },
            children: [new Paragraph({
              children: inlineTextRuns(cell.tokens, { size: 20 }),
            })],
          })
        );
        rows.push(new TableRow({ children: cells }));
      });
      const colW = Math.floor(CONTENT_W / tok.header.length);
      const colWidths = new Array(tok.header.length).fill(colW);
      out.push(new Table({
        width: { size: CONTENT_W, type: WidthType.DXA },
        columnWidths: colWidths,
        rows,
      }));
      out.push(new Paragraph({ children: [new TextRun('')], spacing: { after: 120 } }));
      break;
    }

    case 'hr':
      out.push(new Paragraph({
        children: [new TextRun('')],
        border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: COLOR_H2, space: 1 } },
        spacing: { before: 120, after: 240 },
      }));
      break;

    case 'space':
      // marked emits spacer tokens; ignore (paragraph spacing handles gaps)
      break;

    default:
      // Fall back: render text if present
      if (tok.text) {
        out.push(new Paragraph({
          children: [new TextRun(tok.text)],
          spacing: { after: 120 },
        }));
      }
  }
}

// ── Title page ────────────────────────────────────────────────────────
const titlePage = [
  new Paragraph({ children: [new TextRun({ text: '', break: 4 })] }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'ACP Governance Platform',
      bold: true, size: 48, color: COLOR_TITLE, font: FONT,
    })],
    spacing: { after: 240 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'RBI FREE-AI Conformance Report',
      bold: true, size: 64, color: COLOR_TITLE, font: FONT,
    })],
    spacing: { after: 480 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'Framework for Responsible and Ethical Enablement of Artificial Intelligence',
      italics: true, size: 24, color: COLOR_QUOTE, font: FONT,
    })],
    spacing: { after: 120 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'Reserve Bank of India · Report of the Committee · August 2025',
      italics: true, size: 24, color: COLOR_QUOTE, font: FONT,
    })],
    spacing: { after: 720 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'Per-recommendation mapping with code references, test files, and live-verification commands',
      size: 24, color: COLOR_H3, font: FONT,
    })],
    spacing: { after: 1200 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'ACP version: acpgovernance/acp:v59.5.4-monolith',
      size: 22, font: MONO, color: COLOR_H3,
    })],
    spacing: { after: 80 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'Last refreshed: 2026-04-27',
      size: 22, color: COLOR_H3, font: FONT,
    })],
    spacing: { after: 80 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: DEPLOY_URL ? `Live deployment: ${DEPLOY_URL}` : DEPLOY_LABEL,
      size: 22, color: COLOR_H3, font: FONT,
    })],
    spacing: { after: 80 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({
      text: 'Centralised dependency: https://license.acpgovernance.com (license validation only)',
      size: 18, color: COLOR_QUOTE, font: FONT, italics: true,
    })],
    spacing: { after: 80 },
  }),
  new Paragraph({ children: [new PageBreak()] }),
];

// ── TOC page ──────────────────────────────────────────────────────────
const tocPage = [
  new Paragraph({
    heading: HeadingLevel.HEADING_1,
    children: [new TextRun({ text: 'Table of Contents', color: COLOR_H1 })],
    spacing: { before: 0, after: 240 },
  }),
  new TableOfContents('Table of Contents', { hyperlink: true, headingStyleRange: '1-3' }),
  new Paragraph({ children: [new PageBreak()] }),
];

// ── Body ──────────────────────────────────────────────────────────────
const body = [];
// Skip the H1 title from the markdown (we have our own title page).
let i = 0;
if (tokens[0]?.type === 'heading' && tokens[0].depth === 1) i = 1;
for (; i < tokens.length; i++) renderBlock(tokens[i], body);

// ── Compose document ──────────────────────────────────────────────────
const doc = new Document({
  creator: 'ACP Governance Platform',
  title: 'RBI FREE-AI Conformance Report',
  description: 'Per-recommendation mapping of ACP coverage against RBI FREE-AI Aug 2025',

  styles: {
    default: { document: { run: { font: FONT, size: 22 } } },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 36, bold: true, color: COLOR_H1, font: FONT },
        paragraph: { spacing: { before: 360, after: 180 }, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 30, bold: true, color: COLOR_H2, font: FONT },
        paragraph: { spacing: { before: 300, after: 120 }, outlineLevel: 1 } },
      { id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 26, bold: true, color: COLOR_H3, font: FONT },
        paragraph: { spacing: { before: 240, after: 120 }, outlineLevel: 2 } },
      { id: 'Heading4', name: 'Heading 4', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 24, bold: true, italics: true, color: COLOR_H3, font: FONT },
        paragraph: { spacing: { before: 180, after: 80 }, outlineLevel: 3 } },
    ],
  },

  numbering: {
    config: [
      { reference: 'bullets', levels: [{
        level: 0, format: LevelFormat.BULLET, text: '\u2022', alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
      { reference: 'numbers', levels: [{
        level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] },
    ],
  },

  sections: [{
    properties: {
      page: {
        size: { width: PAGE_W_DXA, height: PAGE_H_DXA, orientation: PageOrientation.PORTRAIT },
        margin: { top: MARGIN, right: MARGIN, bottom: MARGIN, left: MARGIN },
      },
    },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({ text: 'ACP × RBI FREE-AI Conformance · Page ', size: 18, color: COLOR_QUOTE }),
            new TextRun({ children: [PageNumber.CURRENT], size: 18, color: COLOR_QUOTE }),
            new TextRun({ text: ' of ', size: 18, color: COLOR_QUOTE }),
            new TextRun({ children: [PageNumber.TOTAL_PAGES], size: 18, color: COLOR_QUOTE }),
          ],
        })],
      }),
    },
    children: [...titlePage, ...tocPage, ...body],
  }],
});

Packer.toBuffer(doc).then((buf) => {
  fs.writeFileSync(OUT, buf);
  const stat = fs.statSync(OUT);
  console.log(`OK: ${OUT}  (${(stat.size / 1024).toFixed(1)} KB)`);
});
