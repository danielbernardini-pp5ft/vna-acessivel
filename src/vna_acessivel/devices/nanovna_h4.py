from __future__ import annotations

import functools
import re
import threading
import time

from .base import (
    Device,
    DeviceError,
    OperationCancelled,
    ProgressCallback,
    Transport,
    TransportError,
    TransportTimeout,
)
from ..domain.calculations import parse_battery_millivolts, sort_points
from ..domain.models import (
    BatteryStatus,
    DeviceCapabilities,
    DeviceInfo,
    SdFile,
    SweepConfig,
    SweepPoint,
)

PROMPT = b"ch>"
DEFAULT_TIMEOUT = 3.0
CAL_TIMEOUT = 15.0
FIXED_SWEEP_WAIT_S = 1.5
MAX_SD_FILE_BYTES = 32 * 1024 * 1024

_MULTIPLIERS = {
    "": 1.0,
    "k": 1e3,
    "m": 1e6,
    "g": 1e9,
}


def _serialized(method):
    """Executa operações do driver uma por vez no mesmo transporte."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


class NanoVNAH4(Device):
    name = "NanoVNA-H4"

    def __init__(
        self,
        transport: Transport,
        default_timeout: float = DEFAULT_TIMEOUT,
        fixed_sweep_wait_s: float = FIXED_SWEEP_WAIT_S,
        protocol_hook=None,
    ):
        self.transport = transport
        self.default_timeout = default_timeout
        self.fixed_sweep_wait_s = fixed_sweep_wait_s
        self.protocol_hook = protocol_hook
        self._info = DeviceInfo()
        self._capabilities = DeviceCapabilities()
        self._connected = False
        self._sweep_paused_for_cal = False
        self._lock = threading.RLock()

    @property
    def capabilities(self) -> DeviceCapabilities:
        return self._capabilities

    @property
    def info(self) -> DeviceInfo:
        return self._info

    def connect(self) -> DeviceInfo:
        self.transport.open()
        self._connected = True
        try:
            self._info = self.identify()
        except Exception:
            self._connected = False
            try:
                self.transport.close()
            except Exception:
                pass
            raise
        return self._info

    def disconnect(self) -> None:
        self._connected = False
        self._sweep_paused_for_cal = False
        try:
            self.transport.close()
        except Exception:
            pass

    @_serialized
    def identify(self) -> DeviceInfo:
        info_error = ""
        try:
            # O NanoVNA-F original responde "Command not recognised." aos
            # comandos que não existem. Essas respostas não são dados do aparelho.
            info_text = self._clean_probe_text(self._command("info"))
        except DeviceError as exc:
            info_text = ""
            info_error = str(exc)
        try:
            version_text = self._clean_probe_text(self._command("version"))
        except (DeviceError, TransportError):
            version_text = ""
        try:
            help_text = self._clean_probe_text(self._command("help", 5.0))
        except (DeviceError, TransportError):
            help_text = ""
        current_sweep = ""
        try:
            current_sweep = self._command("sweep")
        except (DeviceError, TransportError):
            current_sweep = ""
        try:
            serial_number = self._clean_probe_text(self._command("SN"))
        except (DeviceError, TransportError):
            serial_number = ""

        identified = bool(
            info_text
            or version_text
            or help_text
            or self._parse_sweep_triplet(current_sweep)
        )
        if not identified:
            # O NanoVNA-F original não tem info/version/help úteis,
            # mas responde ao estado de calibração.
            try:
                cal_probe = self._command("cal").lower()
            except (DeviceError, TransportError):
                cal_probe = ""
            identified = any(
                token in cal_probe
                for token in ("load", "open", "short", "cal'ed")
            )

        if not identified:
            raise DeviceError(
                "O equipamento não respondeu aos comandos de um NanoVNA de console "
                "de texto. Verifique a porta e se o firmware usa console de texto "
                "(NanoVNA-H, H4 ou F). Modelos NanoVNA V2, S-A-A-2, LiteVNA e "
                "VNA6000 usam protocolo binário e não são suportados."
                + (f" Detalhe: {info_error}" if info_error else "")
            )

        fallback_model = self._clean_model_name(
            getattr(self.transport, "fallback_model", None)
        )
        if fallback_model and not (
            "nanovna" in fallback_model.lower() or "vna" in fallback_model.lower()
        ):
            fallback_model = None
        info_model = self._parse_model(info_text)
        version_model = self._parse_model(version_text)
        if info_model and info_model.lower() != "nanovna":
            model = info_model
        elif version_model:
            # O firmware 1.0.2 do NanoVNA-F responde info="NanoVNA Shell" e
            # informa o modelo e a versão reais na resposta de version.
            model = version_model
        else:
            model = info_model or fallback_model or "desconhecido"
        fixed_101 = self._is_fixed_101_console(
            info_text, help_text, current_sweep, model
        )
        if fixed_101 and "nanovna" not in model.lower():
            model = "NanoVNA-F"
        firmware = self._parse_firmware(version_text, fixed_101)
        self._info = DeviceInfo(
            model=model,
            firmware=firmware,
            serial=self._parse_serial(serial_number),
            info_text=info_text,
            help_text=help_text,
            identified=identified,
        )
        self._capabilities = self._build_capabilities(
            info_text, help_text, current_sweep, model
        )
        return self._info

    @_serialized
    def scan(
        self,
        config: SweepConfig,
        progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
    ) -> list[SweepPoint]:
        if not self._connected:
            raise DeviceError("Conecte o equipamento antes de iniciar a varredura.")
        self._validate_config(config)
        self._check_cancel(cancel)
        if progress:
            progress(
                "Iniciando varredura de "
                f"{config.start_hz / 1e6:.6f} MHz a {config.stop_hz / 1e6:.6f} MHz "
                f"com {config.points} pontos."
            )
        errors: list[str] = []
        points: list[SweepPoint] | None = None
        # Apenas no NanoVNA-F 1.0.2 com sweep por pontos: a varredura contínua
        # ativa faz scan/sweep expirarem. Pausa durante a medição e retoma no fim.
        pause_for_scan = self._should_pause_sweep_for_scan()
        if pause_for_scan:
            try:
                self._command("pause")
                self._sweep_paused_for_cal = True
            except Exception:
                pass
        try:
            if self._capabilities.supports_scan:
                try:
                    points = self._scan_ascii(config, cancel)
                except OperationCancelled:
                    raise
                except DeviceError as exc:
                    errors.append(str(exc))
            if points is None:
                try:
                    points = self._sweep_and_data(config, cancel)
                except OperationCancelled:
                    raise
                except DeviceError as exc:
                    errors.append(str(exc))
        finally:
            if pause_for_scan:
                self._resume_sweep_after_cal()
        if points is None:
            parts = [error.strip().rstrip(".") for error in errors if error.strip()]
            detail = "; ".join(parts) + "." if parts else "resposta inválida."
            raise DeviceError(f"Não foi possível concluir a varredura: {detail}")
        self._check_cancel(cancel)
        if len(points) != config.points:
            raise DeviceError(
                "Varredura incompleta: recebidos "
                f"{len(points)} de {config.points} pontos. "
                "O resultado não foi aceito como medição válida."
            )
        points = sort_points(points)
        if progress:
            progress(f"Varredura concluída com {len(points)} pontos.")
        return points

    def _should_manage_sweep_for_cal(self) -> bool:
        caps = self._capabilities
        if (
            caps.min_points == 101
            and caps.max_points == 101
            and not caps.supports_sweep_points
        ):
            return True
        help_lower = (self._info.help_text or "").lower()
        return bool(
            self._is_original_f_model(self._info.model)
            and re.search(r"\bpause\b", help_lower)
            and re.search(r"\bresume\b", help_lower)
            and re.search(r"\bsweep\b", help_lower)
        )

    def _should_pause_sweep_for_scan(self) -> bool:
        return bool(
            self._capabilities.supports_sweep_points
            and self._should_manage_sweep_for_cal()
        )

    def _resume_sweep_after_cal(self) -> None:
        if not self._sweep_paused_for_cal:
            return
        try:
            self._command("resume")
        except Exception:
            pass
        self._sweep_paused_for_cal = False

    @_serialized
    def read_cal_status(self) -> str:
        if not self._should_manage_sweep_for_cal():
            return self._command("cal")
        if not self._sweep_paused_for_cal:
            try:
                self._command("pause")
                self._sweep_paused_for_cal = True
            except Exception:
                pass
        last_error: DeviceError | None = None
        try:
            # O firmware 1.0.2 do NanoVNA-F pode demorar a responder ao estado
            # da calibração enquanto a varredura contínua está ativa.
            for attempt in range(2):
                try:
                    return self._command(
                        "cal", max(self.default_timeout, CAL_TIMEOUT)
                    )
                except DeviceError as exc:
                    last_error = exc
                    message = str(exc).lower()
                    if "tempo esgotado" not in message and "timeout" not in message:
                        raise
                    if attempt == 0:
                        time.sleep(0.5)
            if last_error is not None:
                raise last_error
            return ""
        finally:
            self._resume_sweep_after_cal()

    @_serialized
    def read_battery_status(self) -> BatteryStatus:
        """Lê a tensão da bateria pelo comando vbat, quando disponível."""
        try:
            raw = self._command("vbat", max(self.default_timeout, 3.0))
            voltage_mv = parse_battery_millivolts(raw)
            return BatteryStatus(voltage_mv, raw, voltage_mv is not None)
        except DeviceError as exc:
            return BatteryStatus(None, str(exc), False)

    @_serialized
    def list_sd_files(self) -> list[SdFile]:
        if not self._connected:
            raise DeviceError("Conecte o equipamento para listar o cartão SD.")
        if not self._capabilities.supports_sd_card:
            raise DeviceError(
                "Este firmware não oferece a listagem do cartão SD."
            )
        response = self._command(
            "sd_list", max(self.default_timeout, 6.0)
        ).strip()
        if not response:
            return []
        if "err: no card" in response.lower():
            raise DeviceError(
                "Cartão microSD não encontrado ou não inserido no NanoVNA."
            )
        lower = response.lower()
        if (
            "sd_list?" in lower
            or "usage:" in lower
            or "not recognised" in lower
            or "not recognized" in lower
        ):
            raise DeviceError(
                "Este firmware não oferece a listagem do cartão SD."
            )
        files: list[SdFile] = []
        for raw_line in response.split("\n"):
            line = raw_line.strip()
            if not line or line.startswith("ch>"):
                continue
            split = line.rfind(" ")
            if split <= 0:
                continue
            name = line[:split].strip()
            try:
                size = int(line[split + 1 :].strip())
            except ValueError:
                continue
            if not name or name in (".", ".."):
                continue
            files.append(SdFile(name=name, size_bytes=size))
        return sorted(files, key=lambda item: item.name.casefold())

    @_serialized
    def read_sd_file(self, name: str) -> bytes:
        if not self._connected:
            raise DeviceError("Conecte o equipamento para ler o cartão SD.")
        self._validate_sd_file_name(name)
        if not self._capabilities.supports_sd_card:
            raise DeviceError(
                "Este firmware não oferece a leitura de arquivos do cartão SD."
            )
        command_text = f"sd_read {name}"
        echo = (command_text + "\r\n").encode("ascii")
        try:
            self.transport.reset_input_buffer()
            self.transport.write((command_text + "\r").encode("ascii"))
            header = self.transport.read_exact(len(echo) + 4, 8.0)
            if header[: len(echo)] != echo:
                rest = self._try_read_until_prompt(2.0)
                raw = (
                    (header + rest)
                    .decode("ascii", errors="replace")
                    .replace("ch>", "")
                    .strip()
                )
                raise DeviceError(
                    f"Resposta inesperada ao ler \"{name}\" do cartão SD: "
                    f"{raw[:160]}"
                )
            offset = len(echo)
            size = (
                header[offset]
                | (header[offset + 1] << 8)
                | (header[offset + 2] << 16)
                | (header[offset + 3] << 24)
            )
            if size > MAX_SD_FILE_BYTES:
                rest = self._try_read_until_prompt(2.0)
                raw = (
                    (header[offset : offset + 4] + rest)
                    .decode("ascii", errors="replace")
                    .replace("ch>", "")
                    .strip()
                )
                raise DeviceError(self._describe_sd_read_error(raw, name))
            if size > 0:
                timeout = max(10.0, 8.0 + size / 100_000.0)
                data = self.transport.read_exact(size, timeout)
            else:
                data = b""
            self._try_read_until_prompt(5.0)
            return data
        except DeviceError:
            raise
        except TransportTimeout as exc:
            raise DeviceError(
                f"Tempo esgotado ao ler \"{name}\" do cartão SD."
            ) from exc
        except TransportError as exc:
            self._connected = False
            raise DeviceError(
                str(exc) or "Falha de comunicação ao ler o cartão SD."
            ) from exc

    @_serialized
    def delete_sd_file(self, name: str) -> str:
        if not self._connected:
            raise DeviceError("Conecte o equipamento para excluir do cartão SD.")
        self._validate_sd_file_name(name)
        if not self._capabilities.supports_sd_card:
            raise DeviceError(
                "Este firmware não oferece a exclusão de arquivos do cartão SD."
            )
        response = self._command(
            "sd_delete " + name, max(self.default_timeout, 6.0)
        ).strip()
        if "err: no card" in response.lower():
            raise DeviceError(
                "Cartão microSD não encontrado ou não inserido no NanoVNA."
            )
        if "delete:" in response.lower() and response.endswith(" OK"):
            return response
        raise DeviceError(
            f"Não foi possível excluir \"{name}\" do cartão SD."
            + (f" Resposta: {response}" if response else "")
        )

    def _try_read_until_prompt(self, timeout: float) -> bytes:
        try:
            return self.transport.read_until(PROMPT, timeout)
        except TransportError:
            return b""

    @staticmethod
    def _validate_sd_file_name(name: str) -> None:
        if not name.strip() or len(name) > 48:
            raise DeviceError(
                f"Nome de arquivo do cartão SD inválido: \"{name}\"."
            )
        if any(
            ord(char) < 0x20
            or char in (" ", "\t", '"', "'")
            for char in name
        ):
            raise DeviceError(
                "O console do NanoVNA não aceita nomes com espaços ou "
                f"aspas: \"{name}\"."
            )

    @staticmethod
    def _describe_sd_read_error(raw: str, name: str) -> str:
        lower = raw.lower()
        if "no card" in lower:
            return "Cartão microSD não encontrado ou não inserido no NanoVNA."
        if "no file" in lower:
            return f"Arquivo \"{name}\" não encontrado no cartão SD."
        if "sd_read?" in lower or "usage:" in lower:
            return "Este firmware não oferece a leitura de arquivos do cartão SD."
        return (
            f"Falha ao ler \"{name}\" do cartão SD. "
            f"Resposta: {raw[:160]}"
        )

    @_serialized
    def cal_reset(self) -> str:
        """Redefine o estado atual de calibração."""
        return self._command("cal reset", max(self.default_timeout, CAL_TIMEOUT))

    @_serialized
    def cal_open(self) -> str:
        """Coleta o padrão OPEN (S11, Porta 1)."""
        return self._fixed_cal_command("cal open")

    @_serialized
    def cal_short(self) -> str:
        """Coleta o padrão SHORT (S11, Porta 1)."""
        return self._fixed_cal_command("cal short")

    @_serialized
    def cal_load(self) -> str:
        """Coleta o padrão LOAD de 50 ohms (S11, Porta 1)."""
        return self._fixed_cal_command("cal load")

    @_serialized
    def cal_thru(self) -> str:
        """Coleta o padrão THRU (S21, Porta 1-Porta 2)."""
        return self._fixed_cal_command("cal thru")

    @_serialized
    def cal_isolation(self) -> str:
        """Coleta o padrão ISOLN/ISOLATION (S21, carga na Porta 2)."""
        return self._fixed_cal_command("cal isoln")

    @_serialized
    def cal_done(self) -> str:
        """Calcula os termos de erro e finaliza a calibração."""
        return self._command("cal done", max(self.default_timeout, CAL_TIMEOUT))

    @_serialized
    def cal_on(self) -> str:
        """Habilita a correção de calibração."""
        return self._command("cal on")

    @_serialized
    def cal_off(self) -> str:
        """Desabilita a correção de calibração."""
        return self._command("cal off")

    @_serialized
    def save_calibration(self, slot: int) -> str:
        """Salva a calibração atual em um slot de memória (0-4)."""
        if not 0 <= slot <= 4:
            raise DeviceError("O slot de calibração deve estar entre 0 e 4.")
        return self._command(f"save {slot}")

    @_serialized
    def load_calibration(self, slot: int) -> str:
        """Recupera uma calibração salva de um slot de memória (0-4)."""
        if not 0 <= slot <= 4:
            raise DeviceError("O slot de calibração deve estar entre 0 e 4.")
        return self._command(f"recall {slot}")

    @_serialized
    def apply_sweep_config(self, config: SweepConfig) -> str:
        """Envia a faixa de frequência ao equipamento (comando sweep)."""
        if not self._connected:
            raise DeviceError("Conecte o equipamento antes de aplicar a faixa de frequência.")
        self._validate_config(config)
        if self._capabilities.supports_sweep_points:
            return self._command(
                f"sweep {config.start_hz} {config.stop_hz} {config.points}"
            )
        # NanoVNA-F original: sweep aceita só início e fim, usa 101 pontos
        # fixos e imprime usage depois de aplicar a faixa. Esse texto não é erro.
        response = self._command(f"sweep {config.start_hz} {config.stop_hz}")
        return "" if _looks_like_error_response(response) else response

    @_serialized
    def diagnostic_command(self, command: str, timeout: float | None = None) -> str:
        return self._command(command, timeout)

    def _validate_config(self, config: SweepConfig) -> None:
        capabilities = self._capabilities
        if capabilities.min_frequency_hz is not None:
            if config.start_hz < capabilities.min_frequency_hz:
                raise DeviceError(
                    "A frequência inicial está abaixo do limite detectado do equipamento "
                    f"({capabilities.min_frequency_hz / 1e6:.6f} MHz)."
                )
        if capabilities.max_frequency_hz is not None:
            if config.stop_hz > capabilities.max_frequency_hz:
                raise DeviceError(
                    "A frequência final está acima do limite detectado do equipamento "
                    f"({capabilities.max_frequency_hz / 1e6:.6f} MHz)."
                )
        if (
            capabilities.max_points is not None
            and capabilities.max_points == capabilities.min_points
            and config.points != capabilities.max_points
        ):
            raise DeviceError(
                "Este equipamento usa quantidade fixa de "
                f"{capabilities.max_points} pontos. Ajuste a quantidade de "
                f"pontos para {capabilities.max_points}."
            )
        if config.points < capabilities.min_points:
            raise DeviceError(
                f"A quantidade de pontos deve ser pelo menos {capabilities.min_points}."
            )
        if capabilities.max_points is not None and config.points > capabilities.max_points:
            raise DeviceError(
                "A quantidade de pontos excede o máximo detectado de "
                f"{capabilities.max_points}."
            )

    def _scan_ascii(
        self, config: SweepConfig, cancel: threading.Event | None
    ) -> list[SweepPoint]:
        timeout = max(3.0, 0.01 * config.points + 2.0)
        if self._should_pause_sweep_for_scan():
            timeout = max(timeout, CAL_TIMEOUT)
        response = self._command(
            f"scan {config.start_hz} {config.stop_hz} {config.points} 7",
            timeout,
        )
        self._check_cancel(cancel)
        lines = [line for line in response.splitlines() if line.strip()]
        if not lines:
            raise DeviceError("O equipamento não retornou pontos para a varredura.")
        points: list[SweepPoint] = []
        for line in lines:
            stripped = line.strip()
            if _looks_like_error_response(stripped):
                raise DeviceError(f"Resposta do equipamento: {stripped}")
            tokens = line.replace(",", " ").split()
            if len(tokens) == 1 and not _looks_numeric(tokens[0]):
                raise DeviceError(f"Resposta do equipamento: {stripped}")
            if len(tokens) < 3:
                raise DeviceError(
                    "Formato de resposta da varredura não reconhecido."
                )
            try:
                frequency = int(float(tokens[0]))
                s11 = complex(float(tokens[1]), float(tokens[2]))
                s21 = (
                    complex(float(tokens[3]), float(tokens[4]))
                    if len(tokens) >= 5
                    else None
                )
            except ValueError as exc:
                raise DeviceError(
                    "Formato numérico inválido na resposta da varredura."
                ) from exc
            points.append(SweepPoint(frequency, s11, s21))
        return points

    def _sweep_and_data(
        self, config: SweepConfig, cancel: threading.Event | None
    ) -> list[SweepPoint]:
        if not self._capabilities.supports_sweep_points:
            return self._fixed_sweep_and_data(config, cancel)
        if self._should_pause_sweep_for_scan():
            return self._points_sweep_and_data(config, cancel)
        timeout = max(3.0, config.points * 0.02)
        sweep_response = self._command(
            f"sweep {config.start_hz} {config.stop_hz} {config.points}"
        ).strip()
        self._check_cancel(cancel)
        if _looks_like_error_response(sweep_response):
            # Firmwares fixos (como o NanoVNA-F original) usam dois argumentos.
            self._command(f"sweep {config.start_hz} {config.stop_hz}")
            self._check_cancel(cancel)
        frequencies = self._read_frequencies(timeout)
        if len(frequencies) != config.points:
            # Alguns firmwares ignoram a quantidade de pontos; tenta sem ela.
            self._command(f"sweep {config.start_hz} {config.stop_hz}")
            self._check_cancel(cancel)
            retry = self._read_frequencies(max(timeout, len(frequencies) * 0.02))
            if len(retry) == config.points or len(frequencies) != config.points:
                frequencies = retry
        gammas = self._read_gamma_data(max(3.0, len(frequencies) * 0.02))
        return self._finish_points(config, frequencies, gammas, cancel)

    def _fixed_sweep_and_data(
        self, config: SweepConfig, cancel: threading.Event | None
    ) -> list[SweepPoint]:
        """Varredura do NanoVNA-F original com varredura contínua em segundo plano."""
        try:
            self._command("pause")
            toggle = self._temporary_start(config.start_hz, config.stop_hz)
            if toggle is not None:
                self._command(f"sweep {toggle} {config.stop_hz}")
            self._command(f"sweep {config.start_hz} {config.stop_hz}")
            self._command("resume")
            self._wait_fixed_sweep(cancel)
            self._command("pause")
            frequencies = self._read_frequencies(max(5.0, config.points * 0.02))
            self._check_cancel(cancel)
            gammas = self._read_gamma_data(max(5.0, len(frequencies) * 0.02))
            self._check_cancel(cancel)
            return self._finish_points(config, frequencies, gammas, cancel)
        finally:
            try:
                self._command("resume")
            except Exception:
                pass

    def _points_sweep_and_data(
        self, config: SweepConfig, cancel: threading.Event | None
    ) -> list[SweepPoint]:
        """Varredura com pontos no NanoVNA-F 1.0.2, pausando a varredura contínua."""
        try:
            self._command("pause")
            self._sweep_paused_for_cal = True
            toggle = self._temporary_start(config.start_hz, config.stop_hz)
            if toggle is not None:
                self._command(
                    f"sweep {toggle} {config.stop_hz} {config.points}",
                    max(self.default_timeout, CAL_TIMEOUT),
                )
            self._command(
                f"sweep {config.start_hz} {config.stop_hz} {config.points}",
                max(self.default_timeout, CAL_TIMEOUT),
            )
            self._command("resume")
            self._sweep_paused_for_cal = False
            self._wait_fixed_sweep(cancel)
            self._command("pause")
            self._sweep_paused_for_cal = True
            timeout = max(5.0, config.points * 0.02)
            frequencies = self._read_frequencies(timeout)
            self._check_cancel(cancel)
            gammas = self._read_gamma_data(max(5.0, len(frequencies) * 0.02))
            self._check_cancel(cancel)
            return self._finish_points(config, frequencies, gammas, cancel)
        finally:
            self._resume_sweep_after_cal()

    def _refresh_fixed_sweep_for_collect(self) -> None:
        """Força uma varredura nova antes de coletar um padrão no NanoVNA-F."""
        try:
            self._command("pause")
            self._sweep_paused_for_cal = True
        except Exception:
            self._sweep_paused_for_cal = False
        try:
            triplet = self._parse_sweep_triplet(self._command("sweep"))
        except Exception:
            triplet = None
        if triplet is not None and triplet[0] < triplet[1]:
            start, stop, points = triplet
            toggle = self._temporary_start(start, stop)
            if self._capabilities.supports_sweep_points:
                if toggle is not None:
                    try:
                        self._command(f"sweep {toggle} {stop} {points}")
                    except Exception:
                        pass
                try:
                    self._command(f"sweep {start} {stop} {points}")
                except Exception:
                    pass
            else:
                if toggle is not None:
                    try:
                        self._command(f"sweep {toggle} {stop}")
                    except Exception:
                        pass
                try:
                    self._command(f"sweep {start} {stop}")
                except Exception:
                    pass
        try:
            self._command("resume")
            self._sweep_paused_for_cal = False
        except Exception:
            pass
        self._wait_fixed_sweep(None)
        # Deixa a varredura pausada durante a coleta/consulta de calibração.
        # No firmware 1.0.2 do NanoVNA-F a varredura contínua faz o comando
        # cal expirar por disputa de tempo; pausada, ele responde na hora.
        try:
            self._command("pause")
            self._sweep_paused_for_cal = True
        except Exception:
            self._sweep_paused_for_cal = False

    def _fixed_cal_command(self, command: str) -> str:
        manage_sweep = self._should_manage_sweep_for_cal()
        if manage_sweep:
            self._refresh_fixed_sweep_for_collect()
        try:
            return self._command(command, max(self.default_timeout, CAL_TIMEOUT))
        except Exception:
            if manage_sweep:
                self._resume_sweep_after_cal()
            raise

    @staticmethod
    def _temporary_start(start: int, stop: int) -> int | None:
        if start + 1 < stop:
            return start + 1
        if start > 50_000:
            return start - 1
        return None

    def _wait_fixed_sweep(self, cancel: threading.Event | None) -> None:
        if self.fixed_sweep_wait_s <= 0:
            return
        deadline = time.monotonic() + self.fixed_sweep_wait_s
        while True:
            self._check_cancel(cancel)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(remaining, 0.05))
        self._check_cancel(cancel)

    def _read_gamma_data(self, timeout: float) -> list[complex]:
        data_response = self._command("data 0", timeout)
        gammas: list[complex] = []
        for line in data_response.splitlines():
            stripped = line.strip()
            if _looks_like_error_response(stripped):
                raise DeviceError(f"Resposta do equipamento: {stripped}")
            tokens = line.replace(",", " ").split()
            if not tokens:
                continue
            if len(tokens) < 2:
                raise DeviceError(f"Resposta de dados inválida: {stripped}")
            try:
                gammas.append(complex(float(tokens[0]), float(tokens[1])))
            except ValueError as exc:
                raise DeviceError(
                    f"Resposta de dados inválida: {stripped}"
                ) from exc
        return gammas

    def _finish_points(
        self,
        config: SweepConfig,
        frequencies: list[int],
        gammas: list[complex],
        cancel: threading.Event | None,
    ) -> list[SweepPoint]:
        self._check_cancel(cancel)
        if len(frequencies) != config.points:
            extra = ""
            if (
                len(frequencies) == 101
                and not self._capabilities.supports_scan
                and not self._capabilities.supports_sweep_points
            ):
                extra = " O NanoVNA-F original usa 101 pontos fixos."
            raise DeviceError(
                f"O equipamento retornou {len(frequencies)} frequências "
                f"para {config.points} pontos.{extra}"
            )
        if len(gammas) != len(frequencies):
            raise DeviceError(
                f"O equipamento retornou {len(gammas)} amostras "
                f"para {len(frequencies)} frequências."
            )
        s21 = (
            self._read_s21_data(len(frequencies), max(3.0, len(frequencies) * 0.02))
            if self._capabilities.supports_s21
            else None
        )
        return [
            SweepPoint(f, g, s21[index] if s21 is not None else None)
            for index, (f, g) in enumerate(zip(frequencies, gammas))
        ]

    def _read_frequencies(self, timeout: float) -> list[int]:
        frequency_response = self._command("frequencies", timeout)
        frequencies: list[int] = []
        for line in frequency_response.splitlines():
            stripped = line.strip()
            if _looks_like_error_response(stripped):
                raise DeviceError(f"Resposta do equipamento: {stripped}")
            tokens = line.replace(",", " ").split()
            if not tokens:
                continue
            try:
                frequencies.append(int(float(tokens[0])))
            except ValueError as exc:
                raise DeviceError(
                    f"Resposta de frequências inválida: {stripped}"
                ) from exc
        return frequencies

    def _read_s21_data(
        self, expected_count: int, timeout: float
    ) -> list[complex] | None:
        try:
            response = self._command("data 1", timeout)
        except DeviceError:
            return None
        values: list[complex] = []
        for line in response.splitlines():
            stripped = line.strip()
            if _looks_like_error_response(stripped):
                return None
            tokens = line.replace(",", " ").split()
            if not tokens:
                continue
            if len(tokens) < 2:
                return None
            try:
                values.append(complex(float(tokens[0]), float(tokens[1])))
            except ValueError:
                return None
        return values if len(values) == expected_count else None

    @_serialized
    def _command(self, command: str, timeout: float | None = None) -> str:
        started = time.monotonic()
        try:
            self.transport.reset_input_buffer()
            self.transport.write((command + "\r").encode("ascii"))
            raw = self.transport.read_until(PROMPT, timeout or self.default_timeout)
        except TransportTimeout as exc:
            self._notify_protocol(command, started, "", f"erro: {exc}")
            raise DeviceError(str(exc)) from exc
        except TransportError as exc:
            self._connected = False
            self._notify_protocol(command, started, "", f"erro: {exc}")
            raise DeviceError(str(exc)) from exc
        text = raw.decode("ascii", errors="replace").replace("\r", "\n")
        lines: list[str] = []
        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("ch>"):
                continue
            if stripped == command:
                continue
            lines.append(stripped)
        response = "\n".join(lines)
        self._notify_protocol(command, started, response, "")
        return response

    def _notify_protocol(
        self, command: str, started: float, response: str, note: str
    ) -> None:
        hook = self.protocol_hook
        if hook is None:
            return
        try:
            duration_ms = int((time.monotonic() - started) * 1000)
            hook(command, response, duration_ms, note)
        except Exception:
            pass

    def _build_capabilities(
        self, info_text: str, help_text: str, current_sweep: str, model: str
    ) -> DeviceCapabilities:
        model_lower = model.lower()
        has_nanovna_model = (
            "nanovna" in model_lower or "nanovna" in info_text.lower()
        )
        sweep_triplet = self._parse_sweep_triplet(current_sweep)
        has_info_text = bool(info_text.strip())
        has_help_text = bool(help_text.strip())
        is_original_f = self._is_original_f_model(model)
        min_frequency, max_frequency = self._parse_frequency_range(info_text)
        supports_scan = bool(re.search(r"\bscan\b", help_text))
        supports_cal = bool(re.search(r"\bcal\b", help_text))
        supports_s21 = supports_scan or bool(re.search(r"\bdata\b", help_text))
        supports_sweep_points = True
        supports_sd = bool(re.search(r"\bsd_list\b", help_text)) and bool(
            re.search(r"\bsd_read\b", help_text)
        )
        notes: list[str] = []
        min_points = 2
        max_points = None
        validated = False
        fixed_101 = self._is_fixed_101_console(
            info_text, help_text, current_sweep, model
        )
        if fixed_101:
            min_points = 101
            max_points = 101
            supports_sweep_points = False
            supports_cal = True
            supports_s21 = True
            notes.append(
                "Equipamento de console com 101 pontos fixos (NanoVNA-F original): "
                "usa sweep com início e fim, sem comando scan, e lê S21 por data 1."
            )
            if is_original_f or "nanovna" in model_lower:
                notes.append(
                    "Faixa típica do NanoVNA-F original: 50 kHz a 1 GHz ou 1,5 GHz conforme o firmware; "
                    "o firmware não informa a faixa e o app não bloqueia frequências."
                )
        elif is_original_f:
            # Firmware 1.0.2 do NanoVNA-F: tem scan e sweep com pontos, mas o
            # limite de pontos do F original é 101.
            max_points = 101
            notes.append(
                "NanoVNA-F original: limite de 101 pontos por varredura; "
                "a varredura contínua é pausada durante a calibração."
            )
        elif not has_help_text and (has_nanovna_model or sweep_triplet is not None):
            # Console textual sem help: cal e data 1 existem nos firmwares NanoVNA.
            supports_cal = True
            supports_s21 = True
        hint = getattr(self.transport, "capabilities_hint", None)
        if hint is not None:
            min_frequency = hint.min_frequency_hz or min_frequency
            max_frequency = hint.max_frequency_hz or max_frequency
            min_points = hint.min_points
            max_points = hint.max_points
            supports_scan = hint.supports_scan
            supports_sweep_points = hint.supports_sweep_points
            supports_cal = hint.supports_cal_status
            supports_s21 = hint.supports_s21
            validated = hint.validated
            notes.extend(hint.notes)
        else:
            notes.append(
                "Compatibilidade: console de texto de NanoVNA-H, H4 e F; "
                "validação completa em hardware real apenas no NanoVNA-H4 "
                "com firmware 1.2.44. Calibração, bateria e cartão SD dependem "
                "do firmware."
            )
            notes.append(
                "Limite máximo de pontos não confirmado; valide com o firmware instalado."
            )
        if min_frequency is None:
            notes.append("Faixa mínima não identificada no texto do equipamento.")
        if max_frequency is None:
            notes.append("Faixa máxima não identificada no texto do equipamento.")
        return DeviceCapabilities(
            min_frequency_hz=min_frequency,
            max_frequency_hz=max_frequency,
            min_points=min_points,
            max_points=max_points,
            supports_scan=supports_scan,
            supports_sweep_points=supports_sweep_points,
            supports_s21=supports_s21,
            supports_cal_status=supports_cal,
            supports_sd_card=supports_sd,
            validated=validated,
            notes=tuple(notes),
        )

    @staticmethod
    def _clean_probe_text(raw: str) -> str:
        """Remove respostas de comando não reconhecido usadas como sonda."""
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        if not lines:
            return ""
        all_errors = all(
            lower.startswith("usage")
            or "not recognised" in lower
            or "not recognized" in lower
            or "unknown command" in lower
            or "incorrect command parameter" in lower
            or lower.startswith("error")
            for lower in (line.lower() for line in lines)
        )
        return "" if all_errors else raw.strip()

    @staticmethod
    def _is_original_f_model(model: str) -> bool:
        model_lower = (model or "").lower()
        return bool(
            re.search(r"nanovna[-_ ]?f($|\s|virtual|_|\.)", model_lower)
        ) and not bool(
            re.search(r"(^|[^a-z0-9])(v2|v3|f2|f3|plus)([^a-z0-9]|$)", model_lower)
        )

    @staticmethod
    def _parse_firmware(version_text: str, fixed_101: bool = False) -> str:
        text = (version_text or "").strip()
        if text:
            for pattern in (
                r"Firmware\s+([^\s,;]+)",
                r"Version\s*[:=]\s*([^\s,;]+)",
            ):
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    return match.group(1).strip()
            line = text.splitlines()[0].strip().lstrip(":").strip()
            if line:
                return line
        return "original (sem comando version)" if fixed_101 else "desconhecido"

    @staticmethod
    def _is_fixed_101_console(
        info_text: str,
        help_text: str,
        current_sweep: str,
        model: str,
    ) -> bool:
        if re.search(r"\bscan\b", help_text):
            return False
        is_original_f = NanoVNAH4._is_original_f_model(model)
        if is_original_f:
            return True
        # O firmware original imprime a lista de comandos em help (pause,
        # resume, sweep, data, cal), não tem scan e responde 101 pontos.
        triplet = NanoVNAH4._parse_sweep_triplet(current_sweep)
        if triplet is not None and triplet[2] == 101:
            return True
        help_lower = help_text.lower()
        return bool(
            re.search(r"\bpause\b", help_lower)
            and re.search(r"\bresume\b", help_lower)
            and re.search(r"\bsweep\b", help_lower)
        )

    @staticmethod
    def _parse_model(info_text: str) -> str | None:
        match = re.search(r"Model\s*:\s*(.+)", info_text, re.IGNORECASE)
        if not match:
            match = re.search(r"Board\s*:\s*(.+)", info_text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        model_pattern = re.compile(
            r"\b(NanoVNA(?:[\s_-]?H\s*4|[\s_-]?H|[\s_-]?F(?:[\s_-]*V[23])?|"
            r"[\s_-]?V2(?:\s*Plus4(?:\s*Pro)?|\s*Plus5|\s*Plus)?)?|"
            r"S-?A-?A-?2N?|SAA-?2N?|LiteVNA(?:\s*\d+)?|TinyVNA)\b",
            re.IGNORECASE,
        )
        for line in info_text.splitlines():
            match = model_pattern.search(line)
            if match:
                return match.group(1).strip()
        return None

    @staticmethod
    def _clean_model_name(raw: str | None) -> str | None:
        """Limpa descrições USB genéricas e sufixos como 'Virtual COMPort'."""
        if not raw or not str(raw).strip():
            return None
        cleaned = re.sub(
            r"\s*(virtual)?\s*com\s*port\s*$", "", str(raw).strip(), flags=re.IGNORECASE
        ).strip()
        if not cleaned:
            return None
        lower = cleaned.lower()
        if "nanovna" not in lower and any(
            token in lower
            for token in ("virtual", "usb serial", "serial", "comport", "chibios", "cdc")
        ):
            return None
        return cleaned

    @staticmethod
    def _parse_sweep_triplet(text: str) -> tuple[int, int, int] | None:
        tokens = text.split()
        if len(tokens) < 3:
            return None
        try:
            return int(tokens[0]), int(tokens[1]), int(tokens[2])
        except ValueError:
            return None

    @staticmethod
    def _parse_serial(text: str) -> str:
        for line in text.splitlines():
            candidate = line.strip()
            if not candidate:
                continue
            lower = candidate.lower()
            if any(
                token in lower
                for token in (
                    "not recognised",
                    "not recognized",
                    "not supported",
                    "unknown",
                    "error",
                    "usage",
                )
            ):
                return ""
            if ":" in candidate:
                candidate = candidate.split(":", 1)[1].strip()
            return candidate
        return ""

    @staticmethod
    def _parse_frequency_range(info_text: str) -> tuple[int | None, int | None]:
        range_pattern = re.compile(
            r"([0-9]+(?:[.,][0-9]+)?\s*[kKmMgG]?(?:\s*hz)?)"
            r"\s*(?:~|to\b|\s+a\s+|[-–—])\s*"
            r"([0-9]+(?:[.,][0-9]+)?\s*[kKmMgG]?(?:\s*hz)?)",
            re.IGNORECASE,
        )
        for line in info_text.splitlines():
            lower = line.lower()
            if "freq" not in lower and "hz" not in lower:
                continue
            match = range_pattern.search(line)
            if not match:
                continue
            start = _parse_frequency_token(match.group(1))
            stop = _parse_frequency_token(match.group(2))
            if start is not None and stop is not None:
                if start > stop:
                    start, stop = stop, start
                return int(start), int(stop)
        return None, None

    @staticmethod
    def _first_line(text: str) -> str | None:
        for line in text.splitlines():
            if line.strip():
                return line.strip()
        return None

    @staticmethod
    def _check_cancel(cancel: threading.Event | None) -> None:
        if cancel is not None and cancel.is_set():
            raise OperationCancelled("Operação cancelada pelo usuário.")


def _looks_numeric(token: str) -> bool:
    try:
        float(token)
        return True
    except ValueError:
        return False


def _looks_like_error_response(text: str) -> bool:
    lower = text.strip().lower()
    if not lower:
        return False
    markers = (
        "error",
        "err:",
        "usage:",
        "not recognised",
        "not recognized",
        "not supported",
        "unknown command",
        "exceed",
        "invalid",
    )
    return any(marker in lower for marker in markers)


def _parse_frequency_token(token: str) -> float | None:
    match = re.search(
        r"([0-9]+(?:[.,][0-9]+)?)\s*([kKmMgG]?)\s*(?:hz)?",
        token.strip(),
        re.IGNORECASE,
    )
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    unit = match.group(2).lower()
    return value * _MULTIPLIERS.get(unit, 1.0)
