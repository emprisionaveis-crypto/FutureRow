# O que aconteceu com os dois anexos?

O editor antigo envia o título e o número do documento. O SQLite encontra o mesmo número, exclui a linha e cria outra. Quando a tabela de anexos usa exclusão em cascata, os dois anexos vão embora junto com a linha antiga.

Use Python 3.11 ou superior com SQLite 3.37 ou superior. Abra o terminal na pasta que contém o arquivo `pyproject.toml`. No Windows, você pode trocar `python` por `py`.

```sh
python -m futurerow examples/replace.json
```

O primeiro teste passa porque a tabela original só conhece o número e o título. Na simulação `both`, aparecem os dois problemas. O campo novo perdeu o valor e a quantidade de anexos caiu de dois para zero. A saída 1 é esperada.

```sh
python -m futurerow examples/update.json
python -m futurerow examples/upsert.json
```

As duas alternativas alteram só o título da linha existente. A saída esperada é 0. Para ver o SQL completo, rode `python -m futurerow examples/replace.json --replay both`. Esse comando imprime também os dados do exemplo. Use somente dados fictícios.

## Como testar seu editor

Copie [update.json](../examples/update.json). Em `setup`, crie sua tabela com duas linhas. Em `table` e `key`, indique a tabela e a chave da linha que você quer editar. Cole a instrução em `write`, os parâmetros em `params` e os valores finais permitidos em `expect`.

Se a operação alterar outra linha, a ferramenta avisa. Uma aplicação que grava um histórico a cada edição pode gerar esse aviso de propósito. O [guia de casos](cases.md) explica o que entra na comparação.

Quando a saída for 2, confira primeiro a escrita no esquema original. O exemplo `reimport.json` perde duas ações vinculadas à mensagem já nessa etapa. O FutureRow interrompe a comparação porque a perda já existia.
