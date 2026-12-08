import { Component, OnInit, OnDestroy, ElementRef, HostListener } from '@angular/core';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { ROUTES } from '../sidebar/sidebar.component';
import { Location } from '@angular/common';
import { Router } from '@angular/router';
import { TribunalDataService } from '../../services/tribunal-data.service';
import { AuthService, PerfilSocio, getRoleLabel } from '../../services/auth.service';
import { formatCategoriaLabel } from '../../utils/categoria-label.util';

@Component({
  selector: 'app-navbar',
  templateUrl: './navbar.component.html',
  styleUrls: ['./navbar.component.css']
})
export class NavbarComponent implements OnInit, OnDestroy {
    private readonly destroy$ = new Subject<void>();
    private timers: number[] = [];
    private activeLayerElement: HTMLElement | null = null;
    private listTitles: any[] = [];
    location: Location;
    mobile_menu_visible: any = 0;
    private toggleButton: any;
    private sidebarVisible: boolean;

    isDarkMode = false;

    perfil: PerfilSocio | null = null;

    notifMenuAbierto = false;
    sesionMenuAbierto = false;
    desktopNotifAbierto = false;
    desktopSesionAbierto = false;

    constructor(
      location: Location,
      private element: ElementRef,
      private router: Router,
      public dataService: TribunalDataService,
      private auth: AuthService
    ) {
      this.location = location;
      this.sidebarVisible = false;
    }

    cerrarSesion(): void {
      this.cerrarMenusDesplegables();
      this.auth.logout();
      this.router.navigate(['/login']);
    }

    toggleNotifMenu(event?: Event): void {
      event?.stopPropagation();
      this.notifMenuAbierto = !this.notifMenuAbierto;
      if (this.notifMenuAbierto) {
        this.sesionMenuAbierto = false;
        this.desktopNotifAbierto = false;
        this.desktopSesionAbierto = false;
      }
    }

    toggleSesionMenu(event?: Event): void {
      event?.stopPropagation();
      this.sesionMenuAbierto = !this.sesionMenuAbierto;
      if (this.sesionMenuAbierto) {
        this.notifMenuAbierto = false;
        this.desktopNotifAbierto = false;
        this.desktopSesionAbierto = false;
      }
    }

    toggleDesktopNotif(event?: Event): void {
      event?.stopPropagation();
      this.desktopNotifAbierto = !this.desktopNotifAbierto;
      if (this.desktopNotifAbierto) {
        this.desktopSesionAbierto = false;
        this.notifMenuAbierto = false;
        this.sesionMenuAbierto = false;
      }
    }

    toggleDesktopSesion(event?: Event): void {
      event?.stopPropagation();
      this.desktopSesionAbierto = !this.desktopSesionAbierto;
      if (this.desktopSesionAbierto) {
        this.desktopNotifAbierto = false;
        this.notifMenuAbierto = false;
        this.sesionMenuAbierto = false;
      }
    }

    cerrarMenusDesplegables(): void {
      this.notifMenuAbierto = false;
      this.sesionMenuAbierto = false;
      this.desktopNotifAbierto = false;
      this.desktopSesionAbierto = false;
    }

    @HostListener('document:click', ['$event'])
    onDocumentClick(event: Event): void {
      const target = event.target as HTMLElement | null;
      if (!target || !target.closest('[data-aveit-dropdown]')) {
        this.cerrarMenusDesplegables();
      }
    }

    @HostListener('document:keydown.escape')
    onEscapeKey(): void {
      this.cerrarMenusDesplegables();
    }

    roleLabel(role?: string | null): string {
      return getRoleLabel(role);
    }

    formatCategoria(value?: string | null): string {
      return formatCategoriaLabel(value);
    }

    ngOnInit(){
      this.auth.perfil$.pipe(takeUntil(this.destroy$)).subscribe(perfil => this.perfil = perfil);
      this.listTitles = ROUTES.filter(listTitle => listTitle);
      const navbar: HTMLElement = this.element.nativeElement;
      this.toggleButton = navbar.getElementsByClassName('navbar-toggler')[0];
      this.router.events.pipe(takeUntil(this.destroy$)).subscribe(() => {
        this.cerrarMenusDesplegables();
        this.sidebarClose();
        const $layer: any = document.getElementsByClassName('close-layer')[0];
        if ($layer) {
          $layer.remove();
          this.mobile_menu_visible = 0;
        }
      });

      this.dataService.darkMode$.pipe(takeUntil(this.destroy$)).subscribe(d => this.isDarkMode = d);
    }

    ngOnDestroy(): void {
      this.destroy$.next();
      this.destroy$.complete();
      this.timers.forEach(t => window.clearTimeout(t));
      this.timers = [];
      if (this.activeLayerElement) {
        this.activeLayerElement.onclick = null;
        this.activeLayerElement = null;
      }
    }

    toggleTheme(): void {
      this.dataService.toggleDarkMode();
    }

    sidebarOpen() {
        const toggleButton = this.toggleButton;
        const body = document.getElementsByTagName('body')[0];
        this.timers.push(window.setTimeout(function(){
            toggleButton?.classList.add('toggled');
        }, 500));

        body.classList.add('nav-open');
        this.sidebarVisible = true;
    };

    sidebarClose() {
        const body = document.getElementsByTagName('body')[0];
        if (this.toggleButton) {
          this.toggleButton.classList.remove('toggled');
        }
        this.sidebarVisible = false;
        body.classList.remove('nav-open');
    };

    sidebarToggle() {
        var $toggle = document.getElementsByClassName('navbar-toggler')[0];

        if (this.sidebarVisible === false) {
            this.sidebarOpen();
        } else {
            this.sidebarClose();
        }
        const body = document.getElementsByTagName('body')[0];

        if (this.mobile_menu_visible == 1) {
            body.classList.remove('nav-open');
            const $layer: any = document.getElementsByClassName('close-layer')[0];
            if ($layer) {
                $layer.remove();
            }
            if (this.activeLayerElement) {
                this.activeLayerElement.onclick = null;
                this.activeLayerElement = null;
            }
            this.timers.push(window.setTimeout(function() {
                $toggle?.classList.remove('toggled');
            }, 400));

            this.mobile_menu_visible = 0;
        } else {
            this.timers.push(window.setTimeout(function() {
                $toggle?.classList.add('toggled');
            }, 430));

            const layerElement = document.createElement('div');
            layerElement.setAttribute('class', 'close-layer');

            if (body.querySelector('.main-panel')) {
                document.getElementsByClassName('main-panel')[0].appendChild(layerElement);
            } else if (body.classList.contains('off-canvas-sidebar')) {
                document.getElementsByClassName('wrapper-full-page')[0].appendChild(layerElement);
            }

            this.timers.push(window.setTimeout(function() {
                layerElement.classList.add('visible');
            }, 100));

            this.activeLayerElement = layerElement;
            layerElement.onclick = function(this: any) {
              body.classList.remove('nav-open');
              this.mobile_menu_visible = 0;
              layerElement.classList.remove('visible');
              this.timers.push(window.setTimeout(function() {
                  layerElement.remove();
                  $toggle?.classList.remove('toggled');
              }, 400));
            }.bind(this);

            body.classList.add('nav-open');
            this.mobile_menu_visible = 1;
        }
    };

    getTitle(){
      var titlee = this.location.prepareExternalUrl(this.location.path());
      if(titlee.charAt(0) === '#'){
          titlee = titlee.slice( 1 );
      }
      const queryIdx = titlee.indexOf('?');
      if (queryIdx !== -1) {
          titlee = titlee.slice(0, queryIdx);
      }
      const normalized = titlee.replace(/\/+$/, '') || '/';

      for(var item = 0; item < this.listTitles.length; item++){
          var routeItem = this.listTitles[item];
          var candidates = [routeItem.path].concat(routeItem.aliases || []);
          if (candidates.some((p: string) => normalized === p || normalized.startsWith(p + '/'))) {
              return routeItem.title;
          }
      }
      return 'Mis documentos';
    }
}
