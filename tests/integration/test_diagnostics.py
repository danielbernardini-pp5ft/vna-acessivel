from vna_acessivel import diagnostics


def test_diagnostics_simulator_writes_read_only_report(tmp_path):
    output = tmp_path / "diagnostico.txt"
    exit_code = diagnostics.main(
        ["--sim", "--output", str(output)]
    )
    assert exit_code == 0
    text = output.read_text(encoding="utf-8")
    assert "Relatório de diagnóstico" in text
    assert "NanoVNA-H4" in text
    assert "somente leitura" in text
    assert "Comando: info" in text
    assert "Comando: data 0" in text
    assert "cal" in text


def test_diagnostics_requires_port_or_simulator(capsys):
    exit_code = diagnostics.main([])
    assert exit_code == 2
    captured = capsys.readouterr()
    assert "--sim" in captured.err


def test_diagnostics_rejects_invalid_serial_port(capsys):
    exit_code = diagnostics.main(["--port", "COM999"])
    assert exit_code == 2
    captured = capsys.readouterr()
    assert "Porta serial inválida" in captured.err
