import { Component, OnInit, OnDestroy, Optional } from '@angular/core';
import { Router } from '@angular/router';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { TribunalDataService } from '../../services/tribunal-data.service';
import { AuthService, PerfilSocio, RolRbac, getRoleLabel } from '../../services/auth.service';
import { EventoService } from '../../services/evento.service';

declare const $: any;
export declare interface RouteInfo {
    path: string;
    aliases?: string[];
    title: string;
    icon: string;
    class: string;
    roles?: RolRbac[];
}

/** Módulo del sistema. Sólo el Tribunal se despliega y se navega. */
declare interface ModuloInfo {
    title: string;
    icon: string;
    secciones: RouteInfo[];
}

export const ROUTES: RouteInfo[] = [
    { path: '/mis-documentos', aliases: ['/mis-convocatorias', '/mis-expedientes'], title: 'Mis documentos', icon: 'folder_shared', class: '' },
    { path: '/reglamentos',            title: 'Reglamentos',           icon: 'menu_book',        class: '' },
    { path: '/solicitar-puntos',       title: 'Crear Expediente',      icon: 'assignment_add',   class: '', roles: ['AUTORIDAD_SC', 'REVISORES', 'CD', 'TD'] },
    { path: '/ranking-socios',         title: 'Ranking de Socios',     icon: 'military_tech',    class: '' },
    { path: '/gestionar-expedientes',  title: 'Gestionar Expedientes', icon: 'gavel',           class: '', roles: ['TD', 'CD'] },
    { path: '/calendario-institucional', title: 'Calendario Institucional', icon: 'calendar_month', class: '' },
    { path: '/reportes',               title: 'Reportes & Balance',    icon: 'analytics',       class: '', roles: ['TD', 'CD', 'REVISORES'] },
    { path: '/eventos-asistencia', aliases: ['/eventos', '/asistencia-evento'], title: 'Eventos & Asistencia', icon: 'event_available', class: '', roles: ['AUTORIDAD_SC', 'CD', 'TD', 'ADMIN'] },
    { path: '/admin/parametros',       title: 'Administración',        icon: 'admin_panel_settings', class: '', roles: ['ADMIN'] },
];

/**
 * Módulos fuera de alcance institucional: vacíos ya que todos se integraron en Tribunal.
 */
export const MODULOS_FUERA_DE_ALCANCE: ModuloInfo[] = [];

@Component({
  selector: 'app-sidebar',
  templateUrl: './sidebar.component.html',
  styleUrls: ['./sidebar.component.css']
})
export class SidebarComponent implements OnInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  menuItems: RouteInfo[] = [];
  modulosFueraDeAlcance = MODULOS_FUERA_DE_ALCANCE;
  readonly trackByRuta = (_index: number, item: RouteInfo): string => item.path;
  readonly trackByTitulo = (_index: number, item: ModuloInfo): string => item.title;
  tribunalDesplegado = true;
  perfil: PerfilSocio | null = null;

  constructor(
    public dataService: TribunalDataService,
    private auth: AuthService,
    private router: Router,
    @Optional() private eventoService?: EventoService
  ) { }

  ngOnInit() {
    this.actualizarMenu();
    this.auth.perfil$.pipe(takeUntil(this.destroy$)).subscribe(perfil => {
      this.perfil = perfil;
      this.actualizarMenu();
    });
  }

  isRouteActive(item: RouteInfo): boolean {
    const rawUrl = (this.router.url || '').split('?')[0].split('#')[0].replace(/\/+$/, '') || '/';
    const candidates = [item.path, ...(item.aliases || [])];
    return candidates.some((ruta) => rawUrl === ruta || rawUrl.startsWith(`${ruta}/`));
  }

  onMenuItemClick(item: RouteInfo): void {
    if (item.path === '/eventos-asistencia' && this.isRouteActive(item)) {
      this.eventoService?.solicitarVolverAlListado();
    }
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  actualizarMenu(): void {
    this.menuItems = ROUTES.filter(route => {
      if (!route.roles || route.roles.length === 0) {
        return true;
      }
      return this.auth.tieneRol(...route.roles);
    });
  }

  alternarTribunal(): void {
    this.tribunalDesplegado = !this.tribunalDesplegado;
  }

  roleLabel(role?: string | null): string {
    return getRoleLabel(role);
  }

  get iniciales(): string {
    if (!this.perfil) {
      return 'AV';
    }
    return `${this.perfil.first_name.charAt(0)}${this.perfil.last_name.charAt(0)}`.toUpperCase();
  }

  isMobileMenu() {
      if ($(window).width() > 991) {
          return false;
      }
      return true;
  };
}
