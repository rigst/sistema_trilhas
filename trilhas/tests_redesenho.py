"""Regras do redesenho que a tela não pode errar: números do app (nunca escritos
à mão), o certificado em PDF de verdade, a capa e os troféus que continuam no
app mesmo sem aparecer, e o que sai das telas (texto de "obrigatória")."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from avaliacoes.models import ListaExercicios, Titulo
from trilhas.models import Nivel, Trilha
from trilhas.tests import criar_trilha

User = get_user_model()


class NumerosDoAppTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("num")
        self.client.force_login(self.user)

    @override_settings(VISITOR_EXPIRY_HOURS=72, SIGNUP_ENABLED=True)
    def test_faixa_de_visitante_usa_as_horas_do_settings(self):
        Profile.objects.filter(user=self.user).update(is_visitor=True)
        criar_trilha(self.user)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("Some depois de 72 horas sem uso.", html)
        self.assertIn(reverse("accounts:cadastro"), html)

    @override_settings(SIGNUP_ENABLED=False)
    def test_sem_cadastro_nao_ha_link_criar_conta(self):
        Profile.objects.filter(user=self.user).update(is_visitor=True)
        criar_trilha(self.user)
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertNotIn("Criar conta", html)
        self.client.logout()
        self.assertNotIn("Criar conta", self.client.get(reverse("login")).content.decode())

    def test_xp_e_diamantes_vem_do_profile(self):
        criar_trilha(self.user)
        with (
            mock.patch.object(Profile, "XP_TOPICO", 13),
            mock.patch.object(Profile, "XP_POR_DIAMANTE", 1234),
            mock.patch.object(Profile, "DIAMANTE_A_CADA_N_NIVEIS", 7),
        ):
            html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("<dd>13 XP</dd>", html)
        self.assertIn("A cada 1234 XP ou 7 níveis de jogador", html)

    def test_aviso_sem_diamantes_usa_a_regra_do_profile(self):
        Profile.objects.filter(user=self.user).update(diamantes=0)
        html = self.client.get(reverse("trilhas:criar")).content.decode()
        self.assertIn(f"a cada {Profile.XP_POR_DIAMANTE} XP", html)
        self.assertNotIn("10 níveis de XP", html)


class TelasTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("telas")
        self.client.force_login(self.user)
        self.trilha = criar_trilha(self.user)

    def test_exercicios_sao_opcionais(self):
        nivel = self.trilha.niveis.get(ordem=1)
        nivel.subtopicos.update(lido=True)
        ListaExercicios.objects.create(nivel=nivel, status=ListaExercicios.Status.PRONTA)
        html = self.client.get(reverse("avaliacoes:exercicios", args=[nivel.pk])).content.decode()
        self.assertNotIn("obrigatória antes da avaliação", html)
        self.assertNotIn("liberar a avaliação", html)
        # O botão da avaliação não nasce desabilitado.
        self.assertIn(reverse("avaliacoes:iniciar", args=[nivel.pk]), html)
        self.assertNotIn("disabled>Fazer a avaliação", html)

    def test_capa_continua_no_app_mas_nao_aparece(self):
        Trilha.objects.filter(pk=self.trilha.pk).update(cover_url="https://exemplo.test/capa.jpg")
        html = self.client.get(reverse("trilhas:detalhe", args=[self.trilha.pk])).content.decode()
        self.assertNotIn("capa.jpg", html)
        self.assertNotIn("Nova capa", html)
        # A rota segue de pé (decisão do Rod): o POST continua aceito.
        self.assertEqual(
            reverse("trilhas:nova_capa", args=[self.trilha.pk]),
            f"/trilhas/{self.trilha.pk}/nova-capa/",
        )

    def test_trofeus_viram_seus_titulos_com_o_mesmo_dado(self):
        n1 = self.trilha.niveis.get(ordem=1)
        Nivel.objects.filter(pk=n1.pk).update(status=Nivel.Status.APROVADO)
        Titulo.objects.create(
            trilha=self.trilha, nivel=n1, nome="Iniciante em História", faixa="iniciante"
        )
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("Seus títulos", html)
        self.assertIn("Iniciante em História", html)
        self.assertIn("Bronze", html)
        self.assertIn("1 de 2 níveis", html)

    def test_nenhum_travessao_nas_telas(self):
        nivel = self.trilha.niveis.get(ordem=1)
        for url in (
            reverse("dashboard"),
            reverse("trilhas:detalhe", args=[self.trilha.pk]),
            reverse("trilhas:nivel", args=[nivel.pk]),
            reverse("trilhas:criar"),
            reverse("trilhas:salvos"),
        ):
            self.assertNotIn("—", self.client.get(url).content.decode(), url)


class CertificadoPdfTests(TestCase):
    """Gera o PDF de verdade (sem mock) e confere que a cena entrou nele."""

    def test_pdf_tem_a_cena_o_nome_e_a_data(self):
        try:
            import weasyprint  # noqa: F401
        except (ImportError, OSError):
            self.skipTest("WeasyPrint indisponível neste ambiente")
        from trilhas.certificado import gerar_pdf, html_do_certificado

        user = User.objects.create_user("cert2", first_name="Ana")
        trilha = criar_trilha(user)
        trilha.niveis.update(status=Nivel.Status.APROVADO)
        hoje = timezone.localdate()
        html = html_do_certificado(trilha, "Ana", hoje)
        self.assertIn("Ana", html)
        self.assertIn(hoje.strftime("%d/%m/%Y"), html)
        self.assertIn("alba-2384.webp", html)
        pdf = gerar_pdf(trilha, "Ana", hoje)
        self.assertTrue(pdf.startswith(b"%PDF"))
        # A foto dentro do SVG vira um XObject de imagem no PDF.
        self.assertIn(b"/Subtype /Image", pdf)


class CardSalvoDiagramaTests(TestCase):
    """O card salvo guarda a fonte do Mermaid para redesenhar o diagrama."""

    def test_sanitizador_preserva_a_fonte_nova_e_a_antiga(self):
        from trilhas.mdrender import _sanitizar

        html = _sanitizar(
            '<div class="mermaid" data-fonte="graph TD; A--&gt;B" data-processed="true">svg</div>'
            '<div class="mermaid" data-src="graph LR; C--&gt;D">svg</div>'
        )
        self.assertIn('data-fonte="graph TD; A--&gt;B"', html)
        self.assertIn('data-src="graph LR; C--&gt;D"', html)
        self.assertNotIn("data-processed", html)
