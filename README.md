# VNA Acessível

Aplicativo Windows com interface gráfica acessível para operar NanoVNA com console de texto (NanoVNA-H, H4 e F) com teclado e leitor de tela NVDA. O programa permite conectar ao instrumento, calibrar, medir antenas e transmissão S21, analisar resultados, exportar dados e verificar atualizações pelo GitHub Releases.

## Objetivo

Oferecer uma forma simples e acessível de usar um analisador de antenas NanoVNA, sem depender de interface visual, mouse ou aplicativos externos. Todos os controles têm nomes acessíveis e a operação principal pode ser feita por teclado.

## Equipamento suportado

- **NanoVNA-H4**, firmware 1.2.44, validado em hardware real.
- **NanoVNA-H, NanoVNA-F V2 e NanoVNA-F V3** com firmware de console de texto: compatíveis pelo protocolo (`info`, `help`, `scan`, `sweep`, `frequencies` e `data`), mas não validados em hardware real neste projeto. A faixa de frequência é lida do `info`; os recursos de calibração, bateria e cartão SD são detectados no `help` do firmware.
- **NanoVNA-F original**: suporte implementado e testado em simulador fiel ao protocolo; há também relato real do firmware 1.0.2 by BH5HNU (projeto flyoob). Existem duas variantes de console:
  - **Console antigo**: não tem `info`, `version`, `scan`, `vbat` nem cartão SD; `help` lista comandos (inclui `pause`, `resume`, `sweep`, `data`, `cal`, sem `scan`), usa **101 pontos fixos**, `sweep início fim` (sem quantidade de pontos), imprime `usage:` mesmo ao aplicar a faixa e responde `Command not recognised.` em `info`/`version`/`SN`. O modelo e o firmware são reconhecidos pelo fingerprint do protocolo, mesmo com nome USB genérico; o firmware aparece como `original (sem comando version)`.
  - **Firmware 1.0.2 (BH5HNU/flyoob)**: `info` responde `NanoVNA Shell`; `version` informa `NanoVNA-F ... Firmware 1.0.2`; `help` inclui `scan`, `pause`, `resume`, `sweep`; `sweep` aceita início, fim e pontos. O programa lê modelo e firmware do `version`, limita o F original a **101 pontos** e pausa a varredura contínua antes de coletar cada padrão e ao consultar `cal`, com tempo de espera maior, para o comando de calibração não expirar. Use 101 pontos nas varreduras e na calibração.
  - Em ambas as variantes, antes de cada varredura/coleta o programa força uma varredura nova, espera a atualização dos dados e retoma a varredura ao final.
- **Não suportados:** modelos que usam protocolo binário, como **NanoVNA V2, V2 Plus, V2 Plus4, V2 Plus4 Pro, S-A-A-2/SAA-2N, LiteVNA e VNA6000**. Nesses modelos o programa mostra uma mensagem explicativa ao tentar conectar.
- Comunicação por USB serial (por exemplo, `COM5`). O campo de porta aceita qualquer porta `COM1` a `COM256` digitada manualmente, mesmo que a lista do Windows mostre uma porta antiga como `COM3`.
- Também inclui um **simulador** interno para testes sem aparelho (`--sim`).

Clones com console de texto podem funcionar se responderem aos mesmos comandos; o programa mostra a resposta de erro do firmware quando uma varredura é recusada. Modelos com protocolo binário próprio (NanoVNA V2, S-A-A-2, LiteVNA e VNA6000) não são suportados.

## Requisitos de instalação

### Para usar o instalador ou o executável

- Windows 10 ou Windows 11 (64 bits).
- Não é necessário ter Python instalado.
- Conexão USB com um NanoVNA com console de texto (NanoVNA-H, H4 ou F).
- Internet para verificar e baixar atualizações (opcional).

### Para executar pelo código-fonte

- Python 3.13 (testado com 3.13.12; mínimo declarado 3.10).
- Dependências principais:
  - `wxPython>=4.2,<5` (validado com 4.3.1)
  - `pyserial>=3.5,<4` (validado com 3.5)
- Para desenvolvimento e testes:
  - `pytest>=8`
  - `pywinauto>=0.6.9` (testes de interface e fala do NVDA)
  - `pyinstaller>=6,<7` (geração do executável)
  - NSIS 3 (geração do instalador `.exe`; instale com `winget install NSIS.NSIS` ou baixe em https://nsis.sourceforge.io)

## Instalação e execução

### Instalador pronto

O instalador Windows usa o formato em pasta (`--onedir`), sem extração para a pasta Temp do Windows. Isso evita o erro `Failed to load Python DLL ... python313.dll` causado por antivírus ou bloqueio da pasta temporária. Também há o pacote portátil em ZIP: extraia a pasta e execute `VNA Acessivel.exe` dentro dela (não mova apenas o EXE).

O instalador fica em `dist\VNA-Acessivel-Setup-0.3.13.exe`. Ao executar, ele instala em `%LOCALAPPDATA%\Programs\VNA Acessivel`, cria os atalhos na Área de Trabalho e no Menu Iniciar e registra o desinstalador em Configurações > Aplicativos. Não exige administrador.

Também é possível baixar o instalador na página de Releases do GitHub:
https://github.com/danielbernardini-pp5ft/vna-acessivel/releases

Para instalar sem interação pela linha de comando:

```powershell
& ".\dist\VNA-Acessivel-Setup-0.3.13.exe" /S
```

### Executável portátil

O executável portátil fica em `dist\VNA Acessivel.exe` após a compilação. Basta dar dois cliques ou executar pelo Prompt de Comando/PowerShell:

```powershell
& ".\dist\VNA Acessivel.exe"
```

O programa não abre janela de console. Para conectar automaticamente a uma porta serial:

```powershell
& ".\dist\VNA Acessivel.exe" --port COM5
```

Para abrir com o simulador (sem aparelho):

```powershell
& ".\dist\VNA Acessivel.exe" --sim
```

### Pelo código-fonte

```powershell
pip install -e ".[dev]"
python -m vna_acessivel.main
# ou
python -m vna_acessivel.main --port COM5
# ou, sem hardware
python -m vna_acessivel.main --sim
```

### Como gerar o executável

```powershell
pip install -e ".[build]"
pyinstaller --noconfirm --clean --onefile --windowed --name "VNA Acessivel" --paths src --workpath build --distpath dist --specpath build vna_acessivel_launcher.py
```

O resultado é um único arquivo `dist\VNA Acessivel.exe` (aproximadamente 16 MB).

### Como gerar o instalador

Depois de gerar o executável portátil e com o NSIS instalado:

```powershell
makensis installer\vna_acessivel.nsi
```

O resultado é `dist\VNA-Acessivel-Setup-0.3.13.exe` (aproximadamente 16 MB). O script do instalador está em `installer\vna_acessivel.nsi`; ao publicar uma versão nova, atualize `APP_VERSION` em `src\vna_acessivel\__init__.py`, `pyproject.toml` e `installer\vna_acessivel.nsi`.

## Conexão USB serial

1. Conecte o NanoVNA com console de texto ao Windows por USB.
2. Abra o programa e vá à aba **Equipamento**.
3. Escolha a porta na lista ou digite o nome no campo **Porta serial** (ex.: `COM5`). O campo é editável e aceita qualquer porta de `COM1` a `COM256`; se a lista mostrar uma porta antiga como `COM3`, digite a porta correta ou use **Atualizar lista de portas**. A lista é atualizada ao abrir a aba Equipamento, ao voltar para a janela e antes de conectar, e portas USB aparecem antes das Bluetooth. Pressione Enter ou clique em **Conectar**.
4. O programa identifica modelo (`NanoVNA-H 4`, `NanoVNA-F_V2`, etc.), firmware e faixa de frequência quando disponíveis.
5. O estado da conexão aparece na barra de status.

No NanoVNA-F 1.0.2, a conferência da calibração pausa a varredura contínua durante a medição e retoma no fim. Isso evita o tempo esgotado em `scan` e `sweep` depois de calibrar. Modelos já testados mantêm o fluxo anterior.

A lista de portas é atualizada automaticamente a cada 2,5 s e pelo botão **Atualizar lista de portas**. Ela usa o pyserial e, como reserva no Windows, lê as portas COM ativas no registro (`HKLM\HARDWARE\DEVICEMAP\SERIALCOMM`). Se uma dessas leituras falhar, o erro é registrado no histórico e enviado automaticamente no relatório de diagnóstico.

Também é possível listar as portas pelo diagnóstico:

```powershell
python -m vna_acessivel.diagnostics --list
```

## Relatórios automáticos de erro (diagnóstico)

O aplicativo envia relatórios de erro automaticamente para o GitHub, igual ao AntennaLab/Nanolab. Quando ocorre um erro, o relatório é enviado na hora, sem precisar abrir nenhuma tela. A opção **Enviar relatórios de erro automaticamente** já vem **ligada** por padrão e pode ser desligada em **Configurações**.

- Cada relatório inclui versão, sistema, aparelho/conexão, últimas trocas de protocolo com o NanoVNA, eventos recentes e pilha de erro. Tokens, senhas, e-mails e caminhos pessoais são removidos antes do envio.
- Os relatórios são guardados em `%LOCALAPPDATA%\VNAAcessivel\diagnostics`. Se não houver conexão, ficam pendentes e são reenviados depois.
- O Worker `vna-acessivel-diagnostics` recebe os relatórios e cria uma issue com o rótulo `diagnostics` em `danielbernardini-pp5ft/vna-acessivel`.
- A tela **Ferramentas > Diagnóstico e relatórios de erro...** é opcional: serve só para ver os relatórios, gerar um relatório manual com prévia, enviar pendentes ou apagar relatórios locais. Você não precisa abrir essa tela para enviar erros.
- Para baixar e analisar as issues: `cd tools/diagnostics && npm install && npm run fetch` (ou `node fetch-reports.mjs`). Os arquivos ficam em `D:\nanovna\relatorios-diagnostico` por padrão.
- O endereço do serviço pode ser trocado no build com a variável `VNA_ACESSIVEL_DIAGNOSTICS_URL`.

## Atualização automática

O programa verifica atualizações no GitHub Releases do repositório `danielbernardini-pp5ft/vna-acessivel`.

- Na **versão instalada** (executável `.exe`), a verificação acontece sozinha ao abrir, em segundo plano, sem travar a interface.
- Quando há uma versão mais nova, um diálogo acessível informa a versão e pergunta se você quer baixar e instalar, com os botões **Instalar agora** e **Depois**.
- O instalador é baixado para `%LOCALAPPDATA%\VNAAcessivel\updates`, com conferência de tamanho e de soma SHA-256 quando o GitHub informa o resumo (`digest`).
- Ao instalar, o programa fecha, executa o instalador em modo silencioso (`/S`), instala na pasta do usuário e abre de novo a versão nova.
- No fim da atualização, o script temporário é apagado sem gerar o erro de `cmd` “Não é possível encontrar o arquivo em lotes”.
- Você também pode verificar manualmente pelo menu **Ferramentas > Verificar atualizações...** ou pelo botão **Verificar atualizações** na aba **Ferramentas**.
- Sem internet ou se a consulta falhar, o programa continua funcionando normalmente e registra o aviso no log.
- Ao executar pelo código-fonte, a verificação automática não é feita; a verificação manual baixa o instalador, mas não fecha o programa.
- Para publicar uma atualização, crie um Release com tag de versão (ex.: `v0.2.1`) e anexe um arquivo `.exe` com `Setup` no nome (ex.: `VNA-Acessivel-Setup-0.3.13.exe`). Não são necessárias alterações no código para que os clientes encontrem a nova versão.

## Bateria do NanoVNA

Na aba **Equipamento**, o programa consulta o comando `vbat` e mostra a tensão da bateria com rótulo acessível, por exemplo `4.123 V (estimativa 91%)`. O botão **Ler bateria** repete a leitura; ao conectar, a leitura também é feita em segundo plano. A resposta pode vir como `4123mV` ou `4,123 V`. Se o firmware não suportar o comando ou não responder, o programa mostra `não disponível` sem travar. A estimativa de carga considera uma célula Li-ion entre 3300 mV (0%) e 4200 mV (100%), limitada entre 0% e 100%.

## Calibração

A calibração corrige os erros da porta 1 (S11) e, opcionalmente, da transmissão (S21). Os textos usam **Porta 1** e **Porta 2**, como no NanoVNA.

### Padrões necessários

- **OPEN (aberto):** conector sem carga entre o centro e a blindagem.
- **SHORT (curto):** centro ligado à blindagem.
- **LOAD (carga de 50 Ω, "carga fantasma"):** absorve o sinal e serve como referência de 50 Ω.
- **THRU:** cabo ligado entre a porta 1 e a porta 2, para calibrar S21.
- **ISOLN:** isolamento entre as portas (opcional para cabos curtos).

### Procedimento recomendado

1. Escolha a faixa de frequência e a quantidade de pontos. Exemplo validado: **3 a 150 MHz, 401 pontos**.
2. Na aba **Medição** (ou na aba **Calibração**), pressione **Assistente de calibração**.
3. **Atenção:** a primeira etapa do assistente apaga a calibração ativa após confirmação. Salve antes se precisar.
4. Siga as instruções do assistente para conectar **OPEN**, **SHORT** e **LOAD** na **Porta 1**, uma etapa por vez.
5. Para S21, conecte um cabo coaxial curto entre a **Porta 1** e a **Porta 2** e colete **THRU**. O assistente também orienta o **ISOLN**.
6. O assistente finaliza a calibração (`cal done` / `cal on`), confere com LOAD na Porta 1 e só então pede o **slot de memória (0 a 4)** para salvar.
7. Para usar depois, pressione **Recuperar calibração** na aba **Medição**, escolha o slot e confirme.
8. Confira a calibração com os próprios padrões: OPEN deve mostrar reflexão perto de 1 e impedância muito alta; SHORT deve mostrar reflexão perto de 1 e impedância perto de 0 Ω; LOAD deve mostrar ROE perto de 1 e cerca de 50 Ω.

A calibração salva no slot 0 foi validada em hardware real, incluindo desligar e ligar o aparelho e recuperar com `recall 0`.

### Assistente de calibração guiado

Toda a calibração é feita dentro do assistente, aberto pelo botão em destaque **Assistente de calibração** na aba **Medição** ou pelo botão **Abrir assistente de calibração** na aba **Calibração**. Os antigos botões manuais de coleta/salvamento foram removidos da interface; permanecem a identificação do equipamento, os registros locais e o estado reportado pelo firmware. Há dois fluxos acessíveis:

- **OSL (1 porta):** 7 etapas — preparar faixa, OPEN, SHORT, LOAD, finalizar, conferir com LOAD e salvar.
- **OSL + THRU + ISOLN (2 portas):** 9 etapas — preparar faixa, OPEN, SHORT, LOAD, THRU, ISOLN, finalizar, conferir com LOAD e salvar. Esse tipo inclui S21.

O assistente aceita início e fim em MHz, quantidade de pontos (sugerido 401) e nome da calibração. O **slot de memória (0 a 4) não é pedido no início**: ele é solicitado somente na última etapa, ao salvar. As instruções de cada etapa detalham qual porta usar (**Porta 1** ou **Porta 2**), qual padrão/conector aplicar, como rosquear sem forçar, o que retirar antes e o que conferir. Antes de preparar, pede confirmação porque aplica a faixa, redefine a calibração ativa e apaga a calibração atual do NanoVNA. Depois de aplicar com `sweep`, lê a faixa de volta e confere se início, fim e pontos são iguais aos solicitados; em seguida executa `cal reset` e valida `cal`. Após cada coleta, lê `cal` e valida os sinalizadores (`open`; `open short`; `open short load`; `open short load thru`; `open short load thru isoln`; no DONE, `load Es Er cal'ed` para OSL e com `Et` para 2 portas) e liga a correção com `cal on`. Em caso de erro, mostra a resposta do equipamento, não avança e informa que a calibração ficou incompleta.

A conferência final pede a carga LOAD de 50 Ω na Porta 1, faz uma varredura na faixa calibrada, calcula a ROE máxima e a frequência e aprova somente se a ROE máxima for menor ou igual a 1,50:1. No simulador, o fluxo é concluído e o programa informa que a conferência física com LOAD não foi realizada. Na etapa **Salvar**, o assistente mostra o seletor de slot 0–4; ao confirmar, avisa que o conteúdo do slot será substituído. O salvamento usa `save <slot>` e grava um registro local em `%APPDATA%\VNAAcessivel\calibration_slots.json` com slot, nome, frequência inicial, frequência final, pontos e data/hora; esse registro aparece na aba Calibração e substitui somente o mesmo slot.

Para usar uma calibração já salva, pressione **Recuperar calibração** na aba **Medição**, escolha o slot 0–4, confira o registro local e confirme. O comando `recall <slot>` recupera a calibração do NanoVNA.

As funções novas do assistente e da recuperação foram testadas no simulador; a validação com o NanoVNA físico ainda está pendente.

## Realização de medições

- Aba **Medição**: a tela foi simplificada. No topo ficam em destaque **Assistente de calibração** e **Recuperar calibração**; abaixo, apenas Início e Fim em MHz, quantidade de pontos, **Iniciar varredura (F5)** e **Cancelar (Esc)**. Perfis de faixa, centro/span e canal de FM foram removidos desta aba.
- Aba **Resultados**: resumo, tabela de pontos, pior/melhor ROE e detalhes. Após a varredura, o programa abre esta aba e mostra os valores completos do ponto de menor ROE: frequência, ROE, R, X, |Z|, ângulo de Z, S11, fase de S11, perda de retorno e, quando houver, S21 e atraso de grupo. Use as setas para ver os demais pontos.
- Aba **Antenas**: análise de ROE em faixas de radioamador e informações úteis para antenas. A análise mostra também as métricas avançadas: largura de banda automática da região contínua com ROE menor ou igual ao limite ao redor da ressonância (início, fim, largura e aviso quando atinge o limite da varredura), fator Q estimado da ressonância (frequência dividida pela largura de banda), frequência interpolada em que a reatância X cruza zero mais próxima da ressonância, pico de ganho de S21 em dB e frequência, largura de banda de -3 dB do S21, Q estimado do S21 e aviso quando essa largura atinge o limite da varredura. Opcionalmente, em **Configurações > Exibição para baixa visão**, é possível ligar o **gráfico simples da análise** (ROE × frequência), desligado por padrão. O gráfico tem traço grosso, alto contraste, linha de limite, marcação do menor ROE, faixa dentro do limite, descrição textual do gráfico e consulta dos valores por mouse: ao posicionar o ponteiro sobre a área do gráfico, o ponto medido mais próximo é destacado e aparece uma caixa com todos os parâmetros disponíveis selecionados em **Campos exibidos nos resultados**, um por linha e em português do Brasil.
- Aba **Marcadores**: crie marcadores em frequências específicas (atalho `Ctrl+M` no ponto atual). Quando há S21, o detalhe do ponto e do marcador mostra S21 em dB, |S21|, fase de S21 e atraso de grupo (diferença central com vizinhos, diferença simples nas bordas e fase corrigida entre -π e π; só é calculado com S21).
- Aba **S21**: conecte o dispositivo sob teste entre a porta 1 (entrada) e a porta 2 (saída), informe a faixa, os pontos e pressione **Medir transmissão S21**. O resultado mostra maior e menor transmissão (dB) e uma tabela com frequência, |S21|, dB, fase e atraso de grupo. Use **Copiar resultado S21** para copiar o texto.
- **Atenção:** S21, atraso de grupo e largura de banda de S21 só são válidos com calibração de 2 portas (THRU + ISOLN) na faixa medida.
- A aba **Histórico** mostra os eventos da sessão.

## Cartão microSD do NanoVNA

Em **Ferramentas > Abrir cartão SD do NanoVNA...** ou pelo botão **Cartão SD do NanoVNA**, o programa abre um painel acessível e redimensionável para listar arquivos com nome e tamanho, baixar o arquivo selecionado com diálogo de salvar do Windows gravando os bytes binários sem alteração, excluir arquivo somente após confirmação e atualizar a lista.

O slot microSD serve para guardar calibrações (`.cal`), medições S1P/S2P, capturas de tela, despejo de firmware e scripts. **Pelo console USB do firmware 1.2.44 existem somente `sd_list`, `sd_read` e `sd_delete`; não existe `sd_write`.** Para salvar, abrir ou carregar um arquivo `.cal`, use o menu **SD CARD** do próprio NanoVNA. O programa detecta o suporte pelos comandos `sd_list` e `sd_read` no texto de `help` do equipamento.

A leitura binária envia `sd_read <nome>\r`, lê o eco `<comando>\r\n`, lê 4 bytes em little-endian com o tamanho, lê exatamente essa quantidade de bytes, consome o prompt `ch>` e preserva bytes extras no buffer para o próximo comando. O conteúdo binário não é lido como texto até `ch>`, pois o arquivo pode conter `ch>` ou quebras de linha. Erros tratados: `err: no card` (cartão não encontrado ou não inserido), `err: no file` (arquivo não encontrado), firmware sem suporte, resposta inesperada e limite de segurança de 32 MB. Nomes com espaços, aspas, caracteres de controle ou mais de 48 caracteres são recusados porque o console separa argumentos por espaço. A exclusão nunca ocorre sem confirmação; os testes automáticos usam apenas o cartão simulado e nunca apagam arquivos de um cartão real.

## Exportação dos resultados

Depois de uma medição:

- **Salvar medição (JSON):** guarda configuração, dados, aparelho, data e marcadores. Pode ser aberta novamente em **Arquivo > Abrir medição**.
- **Exportar CSV:** tabela com frequência, S11 real/imaginário, S11 em dB, ROE, impedância, perda de retorno etc.
- **Exportar TXT:** resumo legível e análise da medição.
- **Exportar Touchstone (.s1p):** formato padrão de um parâmetro S para uso em outros programas.

Os arquivos exportados são válidos e foram testados com uma medição real da G5RV (201 pontos, 3 a 30 MHz).

## Acessibilidade e uso com NVDA

- Interface em wxPython com controles nativos e nomes acessíveis.
- Navegação por abas: Equipamento, Medição, Resultados, Marcadores, Antenas, S21, Calibração, Ferramentas, Histórico e Configurações.
- Atalhos principais:
  - `F5`: iniciar varredura
  - `Esc`: cancelar operação
  - `F1`: ajuda e atalhos
  - `F6`: ir para resultados
  - `F7`: ir para marcadores
  - `Ctrl+M`: criar marcador
  - `Ctrl+L`: abrir histórico de eventos
  - `Ctrl+O`: abrir medição
  - `Ctrl+S`: salvar medição
  - `Ctrl+Q`: sair
- Diálogos de confirmação com botões acessíveis ("Confirmar" / "Cancelar").
- Mensagens de status e erros são exibidas em texto e registradas no log.
- Testado com o NVDA e com o Visualizador de Fala do NVDA: título, abas, campos, botões, ajuda (F1) e diálogos de calibração foram verificados por fala real.
- O programa não usa ícones, cores ou posição do mouse como única informação.

### Leitura estruturada dos resultados

A aba **Resultados** mantém a tabela de pontos e apresenta o ponto selecionado em duas seções: **Resumo da medição** (Frequência, ROE, Resistência e Reatância) e **Detalhes técnicos** (Módulo e ângulo da impedância, Parâmetros S11, Parâmetros S21 e Atraso de grupo).

- Cada categoria tem título com nome acessível (`Categoria Frequência`, `Categoria Impedância e ROE`, `Categoria Parâmetros S11` e `Categoria Parâmetros S21`).
- Cada medida é um item separado em uma lista, com nome, valor, unidade e descrição acessível. Não há uma única caixa de texto com todos os resultados.
- Use `Tab` para escolher uma categoria e as setas para percorrer as medidas. `Ctrl+C` ou o botão **Copiar valor da medida selecionada** copia somente a medida escolhida. O botão **Copiar resumo da medição** copia o resumo.
- Os valores são formatados para português do Brasil: vírgula decimal e unidades faladas, como `144 megahertz`, `7,47 para 1`, `50 ohms`, `menos 2,339 decibéis` e `1,997 nanossegundos`. A formatação não altera os valores usados nos cálculos.
- Ao trocar a frequência na tabela, os valores são atualizados sem anunciar cada tecla no leitor de tela. O NVDA lê a medida somente quando o usuário navega até ela.
- Quando a medição não tem S21, a categoria Parâmetros S21 explica que os valores não estão disponíveis.

Alteração registrada em 30/12/2026: a antiga caixa de texto única de resultados foi substituída por títulos de categoria, listas de medidas e cópia individual. Cálculos, protocolo, comunicação USB e aquisição de dados não foram alterados. Os testes automatizados cobrem organização semântica, formatação brasileira, precisão numérica, nomes acessíveis, navegação por teclado, cópia individual, atualização de valores e resumo/detalhes técnicos. A validação de fala real com NVDA depende do Visualizador de Fala aberto e não foi executada nesta alteração; foram executados os testes de árvore de acessibilidade e de nomes acessíveis com wxPython.

### Campos exibidos nos resultados

Na aba **Configurações**, o botão **Campos exibidos nos resultados** abre uma janela separada com checkboxes organizados em quatro categorias: **Frequência** (Frequência medida), **Impedância e ROE** (ROE, Resistência (R), Reatância (X), Módulo da impedância (|Z|) e Ângulo da impedância), **Parâmetros S11** (S11 em decibéis, Fase de S11 e Perda de retorno) e **Parâmetros S21** (S21 em decibéis, Módulo de S21, Fase de S21 e Atraso de grupo).

- Os checkboxes só aparecem depois de acionar o botão; a tela principal de Configurações mostra apenas o botão, a descrição acessível e um resumo da seleção atual.
- Cada checkbox tem rótulo visível, nome acessível com a categoria correspondente (`ROE — Impedância e ROE`), estado marcado/desmarcado anunciado pelo leitor de telas e navegação por `Tab` e barra de espaço. Os botões **Marcar todos**, **Desmarcar todos**, **Aplicar seleção** e **Cancelar** também têm nomes acessíveis.
- Qualquer combinação de campos pode ser escolhida, desde que pelo menos um campo fique marcado. A seleção é guardada em `displayed_result_fields` no `settings.json` e aplicada com **Aplicar e salvar**. Configurações antigas sem esse campo continuam abrindo com todos os campos marcados.
- Os campos desmarcados deixam de aparecer na tabela de pontos, no **Resumo da medição** e nos **Detalhes técnicos**. Categorias sem nenhum campo marcado ficam ocultas. Se nenhum campo do resumo estiver marcado (por exemplo, mostrando apenas S11), a seção de resumo fica oculta e o botão de copiar resumo fica desabilitado.
- Os cálculos, os valores numéricos e os formatos brasileiros não mudam ao ocultar campos; apenas a apresentação é filtrada. Os dados completos da medição continuam preservados internamente.

Alteração registrada em 30/12/2026: seleção de campos por categorias, persistência no `settings.json`, filtro da tabela/Resumo/Detalhes e identificação acessível dos controles. Os testes automatizados cobrem catálogo de campos, combinações, persistência, valores antigos do arquivo, estado dos checkboxes, validação de seleção vazia, nomes acessíveis, filtragem das listas e colunas da tabela e atualização ao trocar a frequência. O diálogo e a tela de Configurações foram verificados em layout simulado com wxPython; a leitura real com NVDA não foi executada.

### Gráfico acessível

Os gráficos são destinados a usuários com baixa visão que não usam leitor de tela. Usuários cegos podem manter os gráficos desligados e usar a apresentação textual dos resultados. Não há navegação dos pontos do gráfico por teclado nem anúncio automático de valores pelo leitor de telas.

O gráfico de ROE × frequência da aba **Antenas** fica **desligado por padrão**: instalações novas, configurações sem a preferência e configurações antigas começam com ele desmarcado. Se o arquivo já tiver `show_analysis_graph` como `true`, a escolha do usuário é preservada. Enquanto o gráfico estiver desligado, nenhum controle de gráfico é criado, nenhum espaço vazio fica reservado e nenhuma atualização gráfica é executada; os resultados textuais e o restante da interface continuam funcionando.

Quando o usuário liga o gráfico, a seção é criada sob demanda. Ela usa as configurações visuais de acessibilidade: tamanho da fonte, cor da fonte, alto contraste e auto-contraste são aplicados ao fundo, aos eixos, aos rótulos e à caixa de consulta, sem alterar as preferências salvas. O título, a descrição e os valores dos eixos acompanham o tamanho da fonte; a altura mínima do gráfico cresce com a fonte para manter os rótulos legíveis. A curva de ROE é sólida e grossa; a linha de limite é tracejada curta; a linha da frequência-alvo é tracejada longa; a faixa dentro do limite, o menor ROE e o ponto sob o mouse têm marcação e contraste próprios.

Ao posicionar o mouse sobre a área do gráfico, o ponto medido mais próximo é destacado com um círculo e uma caixa de alto contraste mostra todos os parâmetros selecionados em **Campos exibidos nos resultados** que estão disponíveis naquela frequência, um por linha (por exemplo: `Frequência: 144 MHz.`, `ROE: 1,35 para 1.`, `Resistência: 48,5 ohms.`, `S11: menos 15,2 decibéis.`). Os valores vêm do ponto medido real; não há interpolação apresentada como medição. Campos sem dados, como S21 quando a medição não tem S21, são omitidos. A caixa é atualizada quando o cursor muda de ponto e é apagada ao sair da área do gráfico.

Alteração registrada em 31/12/2026: gráfico sob demanda e desligado por padrão, consulta por mouse com todos os campos selecionados, integração com fonte, cores e contraste e ajuste dos testes de automação. Cálculos, aquisição e comunicação com o NanoVNA não foram alterados. O desenho do gráfico e a caixa de consulta foram executados em uma janela wxPython real no simulador, sem erro; não foi feita inspeção visual por captura de tela, nem validação real de fala com NVDA, nem teste em NanoVNA físico.

### Exibição para baixa visão

Na aba **Configurações**, o grupo **Exibição para baixa visão** oferece:

- **Tamanho da fonte:** de 8 a 36.
- **Cor da fonte:** automática do sistema, preta, branca, amarela ou ciano.
- **Auto-contraste:** escolhe fundo claro ou escuro para manter o contraste da leitura quando uma cor de fonte é escolhida.
- **Mostrar gráfico simples da análise na aba Antenas:** liga ou desliga o gráfico de ROE × frequência; o padrão é desmarcado. O gráfico tem traço grosso, linha de limite, marcação do menor ROE, faixa dentro do limite, destino opcional, uma descrição textual ao lado e consulta por mouse de todos os campos selecionados disponíveis, em linhas individuais. O fundo, os eixos, os rótulos e a caixa de consulta seguem fonte, cor e auto-contraste; o auto-contraste não altera as preferências salvas.

As opções são salvas em `%APPDATA%\VNAAcessivel\settings.json` e aplicadas ao iniciar e ao pressionar **Aplicar e salvar**.

### Log de erros

O arquivo de log fica em:

```
%APPDATA%\VNAAcessivel\vna_acessivel.log
```

As configurações ficam em `%APPDATA%\VNAAcessivel\settings.json`. Esses arquivos são locais e não fazem parte do repositório.

## Limitações conhecidas

- Suporte validado em hardware real apenas para **NanoVNA-H4** com firmware 1.2.44. Modelos NanoVNA-H, NanoVNA-F original, F V2 e F V3 com console de texto são compatíveis pelo protocolo; o NanoVNA-F original foi testado em simulador de protocolo, mas nenhum desses modelos F/H foi validado em hardware físico neste projeto.
- A seleção editável de porta e a detecção ampliada de modelos foram testadas no simulador e nos testes de interface; não houve novo teste em hardware físico nesta correção. A validação física permanente continua sendo a do NanoVNA-H4 com firmware 1.2.44.
- A atualização automática depende do GitHub Releases estar acessível e de o Release ter um instalador `.exe` com `Setup` no nome. Ela atualiza apenas a versão instalada pelo instalador; não atualiza a execução pelo código-fonte.
- A calibração de transmissão (THRU) foi validada com cabo curto entre as portas. **ISOLN** está disponível, mas não foi validada em hardware real.
- Os limites de frequência/pontos do aparelho real podem não ser lidos automaticamente pelo firmware. No NanoVNA-F original o firmware não informa a faixa; a faixa típica é 50 kHz a 1 GHz ou 1,5 GHz conforme o firmware, mas o programa não bloqueia frequências e limita a varredura a 101 pontos fixos. No NanoVNA-H4 foram testados 50 kHz a 1,5 GHz e 401 pontos.
- **Não há gravação de `.cal` no microSD pelo console USB do firmware 1.2.44**, porque não existe `sd_write`. Para salvar, abrir ou carregar `.cal`, use o menu SD CARD do NanoVNA; o painel do programa apenas lista, baixa (leitura binária) e exclui arquivos.
- Assistente de calibração, recuperação de calibração, opções de exibição, gráfico simples, leitura de bateria, métricas avançadas e cartão SD foram implementados e testados no simulador; a validação em hardware real dessas funções novas ainda está pendente. A conferência do assistente no simulador não é conferência física. O teste de leitura do cartão SD em hardware real não pôde ser concluído nesta versão porque o NanoVNA não estava presente na porta serial no momento da verificação.
- A estimativa de carga da bateria é aproximada (Li-ion de célula única entre 3300 mV e 4200 mV) e não substitui medição do fabricante.
- Medições não são salvas automaticamente; use Salvar.
- O simulador serve para testes de interface e lógica, mas não substitui a validação com o aparelho físico.
- Não há suporte a modelos com protocolo binário (NanoVNA V2, V2 Plus, V2 Plus4, V2 Plus4 Pro, S-A-A-2/SAA-2N, LiteVNA e VNA6000) nem a múltiplos dispositivos simultâneos.
- A interface é em português do Brasil.

## Desenvolvimento e testes

Ambiente validado: Python 3.13.12, wxPython 4.3.1 (wxWidgets 3.3.3), pyserial 3.5, pytest 9.2.0, pywinauto 0.6.9, PyInstaller 6.22.3, NSIS 3.13.

Comandos:

```powershell
python -m compileall -q src tests
pip install -e ".[dev]"
pytest
```

Cobertura atual: **318 testes coletados**. Incluem:

- atualização automática (comparação de versões, escolha do instalador, download com verificação de tamanho e SHA-256, script de instalação silenciosa e diálogo acessível);
- cálculos de ROE, impedância, S11, S21, atraso de grupo, X = 0, largura de banda automática, fator Q, pico e largura de -3 dB de S21;
- driver NanoVNA-H/H4/F com console de texto, normalização e digitação manual de porta serial, detecção de recursos pelo `help` e erros de firmware; transporte serial com leitura binária exata e buffer preservado;
- bateria (`vbat`), respostas em mV ou V e estimativa Li-ion;
- cartão SD simulado: listagem, leitura binária com `\r\nch>` no conteúdo, exclusão, arquivo inexistente, sem cartão, nome inválido e ausência de suporte;
- calibração, faixa de varredura, assistente guiado OSL e OSL+THRU+ISOLN, validação de sinalizadores, conferência com LOAD e registro persistente por slot;
- persistência JSON, registro de calibração e exportações CSV, TXT e Touchstone;
- controlador, análise de antenas e marcadores;
- acessibilidade da interface, incluindo a organização semântica dos resultados, formatação brasileira, cópia individual, navegação por teclado, seleção de campos exibidos e consulta de valores no gráfico por mouse;
- testes de gráfico desligado por padrão, criação sob demanda, preferência de gráfico preservada e consulta por mouse com os campos selecionados;
- testes com leitor de tela NVDA e Visualizador de Fala (podem ser pulados se o Visualizador de Fala não estiver aberto);
- automação de interface com pywinauto.

Alguns testes de fala real exigem que o **Visualizador da Fala do NVDA** esteja aberto (NVDA+N > Ferramentas > Visualizador de Fala). Sem ele, esses testes são pulados automaticamente.

### Testes em hardware real

Também foram feitos testes manuais/assistidos com o NanoVNA-H4 na COM5:

- identificação do modelo e firmware;
- leitura e aplicação de faixa (`sweep` e `scan`);
- calibração OPEN/SHORT/LOAD em 3 a 150 MHz, 401 pontos;
- calibração THRU para S21;
- salvar e recuperar slot 0, inclusive após desligar e ligar;
- medições de antena VHF (144 a 148 MHz) e G5RV (3 a 30 MHz);
- verificação dos arquivos JSON, CSV, TXT e S1P com medição real.
