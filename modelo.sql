
/*==============================================================*/
/* Table: tb_aluno                                              */
/*==============================================================*/
create table dbmsensino.tb_aluno (
    id_aluno bigserial not null,
    nm_aluno varchar(100) not null,
    id_usuario_inclusao int4 not null,
    ts_inclusao timestamp not null,
    constraint pk_tb_aluno primary key (id_aluno)
);

/*==============================================================*/
/* Table: tb_curso                                              */
/*==============================================================*/
create table dbmsensino.tb_curso (
    id_curso serial not null,
    nm_curso varchar(100) not null,
    constraint pk_tb_curso primary key (id_curso)
);

/*==============================================================*/
/* Table: tb_matricula                                          */
/*==============================================================*/
create table dbmsensino.tb_matricula (
    id_matricula serial not null,
    id_aluno int4 not null,
    id_curso int4 not null,
    dt_matricula date not null,
    constraint pk_tb_matricula primary key (id_matricula)
);

alter table dbmsensino.tb_matricula
    add constraint fk_matricula_aluno
    foreign key (id_aluno)
    references dbmsensino.tb_aluno (id_aluno)
    on delete restrict on update restrict;

alter table dbmsensino.tb_matricula
    add constraint fk_matricula_curso
    foreign key (id_curso)
    references dbmsensino.tb_curso (id_curso)
    on delete restrict on update restrict;
