from django.db import models


class Ilustracao(models.Model):
    """Imagem explicativa gerada por IA (Gemini) e auditada por visão (Claude).

    A chave é o hash do prompt final, não o subtópico: o mesmo pedido nunca é
    pago duas vezes, venha de onde vier. O subtópico guardado é só a origem (o
    primeiro texto que pediu); é opcional porque o vídeo e o comando de teste
    também geram ilustrações avulsas.
    """

    class Status(models.TextChoices):
        PENDENTE = "pendente", "Pendente"
        GERANDO = "gerando", "Gerando"
        PRONTA = "pronta", "Pronta"
        REPROVADA = "reprovada", "Reprovada"
        ERRO = "erro", "Erro"

    subtopico = models.ForeignKey(
        "trilhas.Subtopico",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ilustracoes",
    )
    indice = models.PositiveSmallIntegerField("posição no texto", default=0)
    descricao = models.TextField("descrição (pedido do autor)")
    legenda = models.CharField("legenda", max_length=200, blank=True)
    prompt_final = models.TextField("prompt enviado ao gerador")
    prompt_hash = models.CharField("hash do prompt", max_length=64, unique=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDENTE, db_index=True
    )
    imagem = models.ImageField(
        "imagem (WEBP)",
        upload_to="ilustracoes/%Y/%m/",
        blank=True,
        width_field="largura",
        height_field="altura",
    )
    largura = models.PositiveIntegerField(null=True, blank=True)
    altura = models.PositiveIntegerField(null=True, blank=True)
    # Gerações pagas ao Gemini (a regeração depois de uma reprovação conta).
    tentativas = models.PositiveSmallIntegerField("gerações", default=0)
    # A imagem guardada ainda não passou pela auditoria (a chamada falhou):
    # a próxima rodada audita esta mesma imagem em vez de pagar outra.
    aguardando_auditoria = models.BooleanField(default=False)
    motivo_reprovacao = models.TextField("motivo da reprovação", blank=True)
    erro = models.TextField(blank=True)
    custo_estimado_usd = models.DecimalField(
        "custo estimado (USD)", max_digits=8, decimal_places=4, default=0
    )
    criada_em = models.DateTimeField(auto_now_add=True)
    atualizada_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ilustração"
        verbose_name_plural = "ilustrações"
        ordering = ["-criada_em"]

    def __str__(self):
        return self.legenda or self.descricao[:60]
