from sqlalchemy import Column, Integer, String, Boolean, ForeignKey
from sqlalchemy.orm import relationship
from database import Base

class Professor(Base):
    __tablename__ = "professores"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String, index=True, nullable=False)
    disciplina = Column(String, index=True, nullable=False)
    email = Column(String, unique=True, index=True)

    # Relacionamento com a tabela de disponibilidades
    disponibilidades = relationship("Disponibilidade", back_populates="professor", cascade="all, delete-orphan")


class Disponibilidade(Base):
    __tablename__ = "disponibilidades"

    id = Column(Integer, primary_key=True, index=True)
    professor_id = Column(Integer, ForeignKey("professores.id"))
    dia_semana = Column(String, index=True, nullable=False) # Ex: Segunda, Terça...
    hora_inicio = Column(String, nullable=False)            # Ex: "08:00"
    hora_fim = Column(String, nullable=False)               # Ex: "12:00"
    alocado = Column(Boolean, default=False)                # False = Livre, True = Em aula

    professor = relationship("Professor", back_populates="disponibilidades")
