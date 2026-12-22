"""Admin: lista com filtro por status, custo somado no título e prévia."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from ilustracoes.models import Ilustracao

User = get_user_model()


class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("adm", "a@a.com", "x-senha-1"))
        for i, (status, custo) in enumerate(
            [("pronta", "0.07"), ("reprovada", "0.14"), ("erro", "0.00")]
        ):
            Ilustracao.objects.create(
                descricao=f"d{i}",
                prompt_final=f"p{i}",
                prompt_hash=f"{i:064d}",
                status=status,
                custo_estimado_usd=Decimal(custo),
            )

    def test_lista_soma_o_custo_da_selecao(self):
        resp = self.client.get("/admin/ilustracoes/ilustracao/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "3 na seleção, custo somado US$ 0.21")

    def test_filtro_por_status_entra_na_soma(self):
        resp = self.client.get("/admin/ilustracoes/ilustracao/?status__exact=reprovada")
        self.assertContains(resp, "1 na seleção, custo somado US$ 0.14")

    def test_formulario_abre(self):
        ilu = Ilustracao.objects.first()
        resp = self.client.get(f"/admin/ilustracoes/ilustracao/{ilu.pk}/change/")
        self.assertEqual(resp.status_code, 200)
