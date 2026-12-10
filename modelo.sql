
CREATE TABLE tb_aluno (
    id_aluno serial PRIMARY KEY,
    nm_aluno varchar(100)
);

CREATE TABLE tb_curso (
    id_curso serial NOT NULL,
    nm_curso varchar(100),
    CONSTRAINT pk_curso PRIMARY KEY (id_curso)
);

CREATE TABLE tb_oferta (
    id_oferta serial NOT NULL
);

ALTER TABLE tb_oferta
    ADD CONSTRAINT pk_oferta
    PRIMARY KEY (id_oferta);

CREATE TABLE tb_matricula (
    id_matricula integer NOT NULL,
    dt_matricula date
);
