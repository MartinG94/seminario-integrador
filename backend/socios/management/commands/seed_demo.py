"""Carga de datos de demostración para probar el login y el RBAC a mano.

Uso: python manage.py seed_demo
Sólo corre con DEBUG=1: son credenciales conocidas, no deben existir en
producción ni sobre datos reales del padrón.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from socios.models import Role, Socio, Subcomision

UserModel = get_user_model()

DEMO_PASSWORD = "Aveit-Demo-2026!"

DEMO_SOCIOS = [
    ("74907", "Gastiaburu", "Lucas", Role.SOCIO, 2, True),
    ("85194", "Guillén", "Lucas Martín", Role.REVISORES, 4, True),
    ("87414", "Sánchez", "Diego Gabriel", Role.CD, 5, True),
    ("408917", "Rosales", "Nicolás", Role.TD, 6, True),
    ("403655", "Villegas", "Axel René", Role.ADMIN, 5, True),
    ("409953", "Urviola", "Luis", Role.AUTORIDAD_SC, 4, True),
    ("415327", "Quiroz", "Tomas Augusto", Role.SOCIO, 3, True),
    # Cuenta de ejemplo para verificación de baja definitiva (401 Unauthorized)
    ("99001", "Baja", "Socio", Role.SOCIO, 4, False),
]


class Command(BaseCommand):
    help = "Crea o actualiza socios de demostración con su rol RBAC y estado operativo."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo sólo puede ejecutarse con DEBUG=1.")

        subcomision, _ = Subcomision.objects.get_or_create(name="Cómputos")

        for legajo, last_name, first_name, role, social_year, is_enabled in DEMO_SOCIOS:
            numero_socio_val = int(legajo) if legajo.isdigit() else None
            existing = Socio.objects.filter(legajo=legajo).first()
            if existing is not None:
                update_fields: list[str] = []
                if existing.role != role:
                    existing.role = role
                    update_fields.append("role")
                if existing.is_enabled != is_enabled:
                    existing.is_enabled = is_enabled
                    update_fields.append("is_enabled")
                if (
                    numero_socio_val is not None
                    and existing.numero_socio is None
                    and not Socio.objects.filter(numero_socio=numero_socio_val)
                    .exclude(pk=existing.pk)
                    .exists()
                ):
                    existing.numero_socio = numero_socio_val
                    update_fields.append("numero_socio")
                if update_fields:
                    existing.save(update_fields=update_fields)
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"~ {existing.legajo} actualizado: rol={existing.role} "
                            f"enabled={existing.is_enabled} numero_socio={existing.numero_socio}"
                        )
                    )
                else:
                    self.stdout.write(f"= {legajo} ya existe sin cambios")
                continue

            email = f"{legajo}@aveit.test"
            user, _ = UserModel.objects.get_or_create(
                username=legajo,
                defaults={"email": email},
            )
            user.set_password(DEMO_PASSWORD)
            user.save()

            create_numero = (
                numero_socio_val
                if numero_socio_val is not None
                and not Socio.objects.filter(numero_socio=numero_socio_val).exists()
                else None
            )
            socio = Socio.objects.create(
                user=user,
                legajo=legajo,
                numero_socio=create_numero,
                first_name=first_name,
                last_name=last_name,
                email=email,
                subcomision=subcomision,
                social_year=social_year,
                role=role,
                is_enabled=is_enabled,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"+ {socio.legajo} {socio.last_name} "
                    f"rol={socio.role} enabled={socio.is_enabled}"
                )
            )

        self.stdout.write(f"\nContraseña para todos: {DEMO_PASSWORD}")
        from django.core.management import call_command

        try:
            call_command("seed_production_data")
        except Exception as exc:
            self.stdout.write(
                f"Aviso: no se pudo sincronizar seed_production_data automáticamente: {exc}"
            )
