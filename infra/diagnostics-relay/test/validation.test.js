import test from "node:test";
import assert from "node:assert/strict";
import {
  SCHEMA_NAME,
  buildDuplicateComment,
  buildIssue,
  sanitizeText,
  validateReport,
} from "../src/validation.js";

function payload(overrides = {}) {
  return {
    schema: SCHEMA_NAME,
    schema_version: 1,
    report_id: "relatorio-teste-0001",
    created_at_ms: 1798459200000,
    category: "manual_report",
    module: "teste.manual",
    description: "Teste de implantação do Worker.",
    simulated: true,
    platform: "android",
    fingerprint: "a".repeat(64),
    app: { version_name: "0.4.6", version_code: 9, build_date: "2026-12-30T00:00:00Z" },
    device: { manufacturer: "Teste", model: "Curl", os: "Android 15", os_version: "15", sdk_int: 35 },
    usb: { vid_pid: "0483:5740", product: "NanoVNA-F Virtual COMPort" },
    protocol: [{ command: "info", response: "Command not recognised.", duration_ms: 5 }],
    steps: [{ ts: 1798459200000, type: "event", module: "device", message: "Conectado", detail: {} }],
    stack_trace: "",
    install_id: "install-teste-0001",
    ...overrides,
  };
}

test("aceita relatório Android e Windows", () => {
  const android = validateReport(payload());
  assert.equal(android.ok, true);
  assert.equal(android.report.platform, "android");
  assert.equal(android.report.device.os, "Android 15");
  const windows = validateReport(payload({ platform: "windows", device: { manufacturer: "PC", model: "Windows", os: "Windows 11" } }));
  assert.equal(windows.ok, true);
  assert.equal(windows.report.platform, "windows");
  assert.equal(windows.report.device.os, "Windows 11");
});

test("rejeita categoria desconhecida e esquema inválido", () => {
  assert.equal(validateReport(payload({ category: "invasao" })).ok, false);
  assert.equal(validateReport(payload({ schema: "outro" })).ok, false);
});

test("remove dados sensíveis no relatório e na descrição", () => {
  const result = validateReport(payload({
    description: "falha com ghp_123456789012345678901234567890 e usuario@example.com",
  }));
  assert.equal(result.ok, true);
  assert.ok(!result.report.description.includes("ghp_"));
  assert.ok(!result.report.description.includes("@example.com"));
  assert.equal(sanitizeText("C:\\Users\\Daniel\\segredo"), "[caminho removido]\\segredo");
});

test("monta issue com plataforma, marcador e protocolo", () => {
  const report = validateReport(payload({ platform: "windows" })).report;
  const issue = buildIssue(report);
  assert.match(issue.title, /Windows/);
  assert.ok(issue.body.includes("<!-- vna-acessivel-fingerprint: " + "a".repeat(64) + " -->"));
  assert.ok(issue.body.includes("NanoVNA-F Virtual COMPort"));
  assert.ok(issue.body.includes("Command not recognised."));
  assert.ok(buildDuplicateComment(report).includes("Relatório repetido"));
});
