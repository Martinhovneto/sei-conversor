# Política de privacidade — SEI Conversor

Última atualização: 13/10/2026.

- **O que o programa faz com seus arquivos:** lê os PDFs/ZIPs que você escolhe e grava os resultados (Markdown, JSON
  e demais saídas) na pasta que você indicar ou ao lado do arquivo original. Todo o processamento, inclusive o OCR,
  acontece no seu computador.
- **Rede:** o programa não acessa a internet, não envia arquivos, textos, métricas nem relatórios de erro a ninguém.
- **Dados coletados:** nenhum. Não há conta, login, cookies, anúncios ou rastreamento.
- **Arquivos auxiliares:** se o programa estiver instalado numa pasta com acentos no Windows, ele copia os dados de
  idioma do OCR (`por.traineddata`) para `C:\Users\Public\SEIConversor`. Nada além disso é gravado fora das pastas
  de saída escolhidas.
- **Dados pessoais nos documentos:** processos do SEI podem conter nomes, CPFs e outros dados pessoais. Por padrão
  ("mascarar"), CPF, celulares, e-mails pessoais, RG, matrícula SIAPE e chaves de acesso são mascarados em todas as
  saídas; "remover" troca por `[… removido]` e "manter" (só por escolha explícita) deixa como no original. Nomes e
  cargos de signatários (agentes públicos), CNPJ, telefones fixos, e-mails institucionais e endereços são mantidos.
  Mascarar reduz a exposição, mas não é anonimização (LGPD, art. 12): a saída continua contendo dados pessoais
  (nomes de agentes públicos), e quem converte passa a ser controlador desse tratamento, inclusive ao enviar os
  arquivos a serviços de IA.
- **Contato:** abra uma issue no repositório do projeto.

Código-fonte: AGPL-3.0, disponível no repositório do projeto.
