# PS3 Eye — Webcam Virtual

Usa a PlayStation 3 Eye como webcam comum no Windows 11, com correção de imagem,
desfoque/troca de fundo e medidor do microfone.

## Como usar

Dê dois cliques em **`PS3Eye.bat`**.

Na janela, clique em **Iniciar câmera virtual**. Depois, em qualquer aplicativo
(Meet, Zoom, Teams, Discord, WhatsApp Web, OBS), escolha:

- **Câmera:** `OBS Virtual Camera`
- **Microfone:** `Microfone (USB Camera-B4.09.24.1)`

A janela precisa ficar aberta enquanto você usa a câmera — é ela que alimenta a
câmera virtual. Pode minimizar.

## Por que a câmera virtual

A PS3 Eye não é uma webcam UVC. Ela aparece no Windows apenas como uma fonte
**DirectShow** (`PS3 Eye Universal`), e os aplicativos modernos usam Media
Foundation, que ignora esse filtro. A OBS Virtual Camera é aceita por
praticamente tudo, então o programa captura da PS3 Eye e republica por ela.

O microfone é diferente: usa o driver `usbaudio` nativo e já funciona sozinho,
sendo escolhido direto em cada aplicativo. Vídeo e áudio seguem caminhos
separados no Windows.

## Controles

| Seção | O que faz |
|---|---|
| **Modo** | 640x480@30, 640x480@60 ou 320x240@60 — os modos que o filtro realmente entrega |
| **Ganho / Gamma** | Clareiam a imagem por software. Gamma abaixo de 1 levanta as sombras sem estourar as luzes |
| **Vermelho / Azul** | Balanço de branco, para corrigir dominância de cor |
| **Painel do driver** | Abre as propriedades nativas do filtro, onde ficam os controles de hardware |
| **Fundo** | Desligado, desfoque, imagem de arquivo ou cor sólida |
| **Borda** | Suavização do contorno do recorte |
| **Estabilidade** | Média entre frames. Mais alto = contorno mais estável, resposta mais lenta |
| **Sensibilidade** | Limiar do recorte. Suba se pedaços seus somem; desça se sobra fundo em volta |

Os ajustes são salvos em `%APPDATA%\ps3eye-webcam\config.json`.

## Desempenho

Medido nesta máquina, a 640x480:

| Estágio | Custo |
|---|---|
| Correção de imagem (LUT) | 0,6 ms |
| Desfoque do fundo | 1,6 ms |
| Segmentação (MediaPipe) | 9,4 ms |
| Composição | 1,8 ms |
| Geometria | 0,1 ms |
| **Total com fundo ativo** | **~13,5 ms** |

Cabe em 60fps (16,6 ms de orçamento). Sem fundo, o custo cai para menos de 1 ms.
A barra de status mostra fps e ms/frame reais durante o uso.

## Limitações conhecidas

- **Sem controle de hardware do sensor.** O filtro DirectShow não expõe
  exposição nem ganho via OpenCV (todos os `CAP_PROP` retornam −1), então a
  correção é por software e amplifica ruído junto com o brilho. O botão "Painel
  do driver" é a única via para os controles nativos.
- **Máximo de 60fps.** O filtro não entrega os 187fps que o sensor suporta.
  Isso exigiria acesso direto por libusb, contornando o DirectShow.
- **O recorte de fundo depende de luz.** A PS3 Eye fica granulada no escuro e
  imagem ruidosa degrada a máscara. Bordas de cabelo e óculos não ficam
  perfeitas em tempo real na CPU.
- **Só 2 dos 4 canais do microfone têm sinal** — o driver expõe o array de 4
  mics, mas os canais 3 e 4 vêm mudos.

## Se algo der errado

Rode **`PS3Eye-debug.bat`** para ver as mensagens de erro.

| Problema | Causa provável |
|---|---|
| "não abriu" | Outro programa está usando a câmera. Feche OBS, Teams, Zoom, Discord ou a aba do navegador |
| Câmera virtual não abre | Abra o OBS Studio uma vez e clique em "Iniciar Câmera Virtual" para registrá-la |
| Fundo indisponível | Falta o modelo: rode `.venv\Scripts\python.exe tools\download_model.py` |
| Microfone não aparece | Configurações > Privacidade e segurança > Microfone |

## Desenvolvimento

```
.venv\Scripts\python.exe -m unittest discover -s tests -v   # 33 testes
.venv\Scripts\python.exe tools\probe.py                     # sondagem do hardware
.venv\Scripts\python.exe tools\bench.py                     # custo de cada estágio
.venv\Scripts\python.exe tools\smoke_app.py                 # cadeia completa, ao vivo
```

O design e as decisões estão em
[docs/superpowers/specs/2026-08-10-ps3eye-webcam-design.md](docs/superpowers/specs/2026-08-10-ps3eye-webcam-design.md).
