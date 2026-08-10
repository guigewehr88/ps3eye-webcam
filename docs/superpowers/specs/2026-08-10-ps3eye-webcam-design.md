# PS3 Eye como Webcam no Windows 11 — Design

**Data:** 2026-08-10
**Status:** implementado e validado no hardware

## Problema

A PlayStation 3 Eye Camera está conectada via USB e funcional no nível de driver, mas não é
utilizável como webcam nos aplicativos que o usuário usa. O objetivo é que ela apareça como uma
webcam comum em qualquer aplicativo (Meet, Zoom, Teams, Discord, WhatsApp Web, OBS), com
controles de imagem, medidor de nível do microfone e desfoque/substituição de fundo.

## Estado do sistema (levantado em 2026-08-10)

| Componente | Estado |
|---|---|
| Vídeo — `USB\VID_1415&PID_2000&MI_00` | Driver CL-Eye (Code Laboratories) v5.3.0.341, serviço `WinUSB`, classe `Image` |
| Filtro DirectShow 32-bit | `PS3EyeAxFilter.ax` — inútil para aplicativos 64-bit |
| Filtro DirectShow 64-bit | `PS3EyeSourceFilter64.dll` (PS3 Eye Universal Driver), **registrado** como *Video Capture Source* com o nome `PS3 Eye Universal` |
| Áudio — `USB\VID_1415&PID_2000&MI_01` | Driver nativo `usbaudio`, aparece como "Dispositivo de áudio USB" |
| OBS Studio | Instalado, com `obs-virtualcam-module64.dll` presente e a *OBS Virtual Camera* registrada como fonte DirectShow |
| Python | 3.11.2 em `C:\Python311` |
| Compilador | Visual Studio 2019 Build Tools |
| GPU | NVIDIA presente |

O problema real não é o driver: é que aplicativos modernos no Windows usam Media Foundation e
ignoram filtros DirectShow de terceiros como o `PS3 Eye Universal`. A *OBS Virtual Camera*, por
outro lado, é aceita de forma praticamente universal.

## Abordagem escolhida

**Ponte DirectShow → Câmera Virtual.** Capturar da PS3 Eye pelo filtro `PS3 Eye Universal` já
registrado, processar os frames em Python e publicá-los na OBS Virtual Camera. Sem instalar
driver novo, sem compilar nada.

### Alternativas descartadas

- **Acesso direto por libusb** (`pseyepy` / PS3EYEDriver). Daria controle total do sensor
  (640x480@60fps, 320x240@187fps, registradores crus). É viável — MSVC está presente e o
  dispositivo já está em WinUSB — mas exige compilar extensão C, transferências isócronas no
  Windows são problemáticas, e disputaria o dispositivo com o filtro DirectShow. **Mantido como
  plano B** caso a Fase 0 mostre que o filtro atual limita FPS ou não expõe controles.
- **Apenas configurar o OBS.** Zero código, mas exige manter o OBS aberto e não oferece os
  controles pedidos.

## Arquitetura

```
ps3eye-webcam/
├─ ps3eye_webcam/
│  ├─ camera.py        captura via DirectShow; abre por NOME, não por índice
│  ├─ processing.py    correção de imagem + composição de fundo
│  ├─ segmentation.py  máscara alpha de pessoa (MediaPipe)
│  ├─ virtualcam.py    publicação na OBS Virtual Camera (pyvirtualcam)
│  ├─ audio.py         nível RMS do microfone + gravação de teste
│  ├─ config.py        persistência dos ajustes em JSON
│  └─ app.py           janela Tkinter (preview, sliders, VU meter)
├─ tools/probe.py      script de validação da Fase 0
├─ tests/
└─ PS3Eye.bat          atalho de um clique
```

### Fluxo de dados

Três threads, com a câmera virtual isolada da interface:

```
[thread captura]  camera.read()
        │
        ▼  fila de 1 frame (descarta o antigo)
[thread pipeline] processing → segmentation → composição → virtualcam.send()
        │
        ▼  fila de 1 frame (descarta o antigo)
[thread Tk]       preview a ~15 fps
```

Se o preview travar, a câmera virtual não trava junto: numa reunião, o que sai importa mais do
que o que se vê. As filas descartam o frame antigo em vez de acumular, para que a latência não
cresça quando um estágio fica lento.

O áudio roda numa stream independente do `sounddevice`, apenas calculando RMS para o medidor.
Não altera roteamento nem configuração de áudio do sistema.

### Ordem do pipeline de imagem

1. Correção de imagem — ganho digital, gamma, balanço de branco
2. Segmentação — máscara de pessoa
3. Composição do fundo — desfoque, imagem ou cor sólida
4. Geometria — espelho horizontal (padrão ligado), rotação 180°

A correção vem **antes** da segmentação de propósito: o modelo acerta mais numa imagem já
clareada do que na imagem crua e escura da PS3 Eye.

### Segmentação de fundo

MediaPipe Selfie Segmentation. Para manter o custo baixo:

- Inferência em resolução reduzida (~256x144), com a máscara ampliada de volta
- Suavização de borda (feather) configurável
- Média móvel exponencial da máscara entre frames, para o contorno não tremer
- Custo exibido em ms/frame na barra de status
- Chave geral de desligar: o pipeline funciona com o módulo de segmentação descarregado

Modos de fundo: desligado · desfoque (intensidade ajustável) · imagem de arquivo (JPG/PNG, com
enquadramento automático) · cor sólida.

**Limitações conhecidas e aceitas:** a PS3 Eye é um sensor de 2007, 640x480, que fica granulado
com pouca luz, e imagem ruidosa degrada a máscara. Bordas de cabelo e óculos não ficam perfeitas
em tempo real na CPU. O resultado alvo é "bom para reunião", não nível estúdio.

## Interface

Janela única em Tkinter:

- **Vídeo:** resolução (640x480 / 320x240), FPS alvo, exposição (auto/manual), ganho, ganho
  digital, gamma, balanço de branco, espelhar, girar 180°
- **Fundo:** modo, intensidade do desfoque, seleção de imagem, suavização de borda
- **Áudio:** medidor de nível ao vivo do microfone, botão "gravar 5s e ouvir"
- **Controle:** iniciar/parar câmera virtual, FPS real e ms/frame na barra de status

Ajustes persistem em `%APPDATA%\ps3eye-webcam\config.json`.

## Tratamento de erros

| Situação | Comportamento |
|---|---|
| Câmera não encontrada | Mensagem listando as fontes DirectShow que existem, para diagnóstico |
| Câmera ocupada por outro app | Mensagem explícita de dispositivo em uso, sem travar a janela |
| OBS Virtual Camera não registrada | Instrução para abrir o OBS e acionar "Iniciar Câmera Virtual" uma vez |
| USB desconectado durante o uso | Reconexão automática com backoff; status na barra |
| Queda de FPS | FPS real e ms/frame visíveis na barra de status |
| Falha ao carregar o MediaPipe | Segmentação desativada com aviso; o resto continua funcionando |

## Testes

- **Fase 0 (`tools/probe.py`), antes de qualquer implementação:** enumerar fontes DirectShow por
  nome, abrir a PS3 Eye, testar resoluções e FPS reais, verificar quais `CAP_PROP` são
  graváveis (exposição, ganho, WB), salvar um JPG, gravar 3s do microfone e reportar nível e
  número de canais, importar o MediaPipe e carregar o modelo, e publicar frames sintéticos na
  OBS Virtual Camera. O resultado decide se a abordagem escolhida se sustenta ou se é preciso
  cair no plano B.
- **Unitários:** as funções de `processing.py` são puras sobre arrays numpy — ganho, gamma,
  espelho, composição com máscara — e testáveis diretamente.
- **Integração:** publicar uma sequência conhecida de frames na câmera virtual e conferir a
  recepção.

## Resultado da Fase 0 e o que ele mudou

A sondagem confirmou a abordagem escolhida e obrigou a três ajustes:

1. **Nenhum controle de sensor é gravável.** Todos os `CAP_PROP` (exposição,
   ganho, balanço de branco, brilho) retornam −1 pelo filtro DirectShow. A
   correção passou a ser inteiramente por software, com um botão extra que abre
   o painel nativo do driver via `CAP_PROP_SETTINGS` — a única via restante para
   os controles de hardware. O brilho médio de 103/255 no frame cru indica que a
   exposição automática interna do filtro funciona bem sozinha.
2. **O teto real é 60fps.** 640x480@60 entrega 59,0 fps medidos e 320x240@60
   entrega 59,9. Pedidos de 75fps ou mais caem para 30fps e revertem a
   resolução, então a lista de modos foi limitada aos três que funcionam.
3. **O microfone tem 4 canais, mas só 2 com sinal.** Os canais 3 e 4 vêm em
   silêncio absoluto. O medidor lê apenas 2 canais, pela interface WASAPI.

O `mediapipe` resolvido pelo pip foi a versão 1.0.0, que removeu a API
`mp.solutions` e não embute mais modelos. A segmentação usa a API atual
(`tasks.vision.ImageSegmenter`) com o `selfie_segmenter.tflite` baixado
separadamente por `tools/download_model.py`.

## Desempenho medido

| Estágio | Custo a 640x480 |
|---|---|
| Correção de imagem (LUT) | 0,6 ms |
| Desfoque do fundo | 1,6 ms |
| Segmentação | 9,4 ms |
| Composição | 1,8 ms |
| Geometria | 0,1 ms |
| **Total com fundo ativo** | **~13,5 ms** |

A composição foi o gargalo da primeira versão: 12,3 ms em float32 do numpy, mais
da metade do orçamento de um frame a 30fps. Refeita em ponto fixo de 8 bits com
as rotinas SIMD do OpenCV, caiu para 1,8 ms — 6,5x mais rápida, com erro máximo
de 2 níveis em 255. Isso levou o pipeline completo de 25,1 para 14,4 ms por
frame, colocando 60fps dentro do alcance.

## Dependências

`opencv-python`, `numpy`, `pyvirtualcam`, `sounddevice`, `mediapipe`, `pygrabber`

Todas com wheel pronta para Python 3.11 no Windows; nenhuma exige compilação. O `pygrabber`
serve para enumerar dispositivos DirectShow **por nome** — abrir por índice numérico é frágil,
porque os índices mudam quando outras câmeras entram ou saem.

## Fora de escopo

- Processamento ou roteamento de áudio (ganho, supressão de ruído) — exigiria dispositivo de
  áudio virtual de terceiros
- Driver Media Foundation nativo — exigiria driver assinado
- Gravação em arquivo, detecção de movimento, múltiplas câmeras
