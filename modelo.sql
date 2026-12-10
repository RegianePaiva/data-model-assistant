CREATE TABLE aluno (
    id_aluno integer PRIMARY KEY,
    nome varchar(100),
    fl_ativo boolean,
    dt_nascimento date,
    nm_responsavel_legal_aluno_completo varchar(100)
);