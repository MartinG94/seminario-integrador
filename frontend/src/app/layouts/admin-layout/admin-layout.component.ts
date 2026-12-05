import { Component, OnInit, OnDestroy, AfterViewInit } from '@angular/core';
import { Location, PopStateEvent } from '@angular/common';
import { Router, NavigationEnd, NavigationStart } from '@angular/router';
import PerfectScrollbar from 'perfect-scrollbar';
import * as $ from "jquery";
import { Subject } from 'rxjs';
import { filter, takeUntil } from 'rxjs/operators';

@Component({
  selector: 'app-admin-layout',
  templateUrl: './admin-layout.component.html',
  styleUrls: ['./admin-layout.component.scss']
})
export class AdminLayoutComponent implements OnInit, AfterViewInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private locationSub: { unsubscribe: () => void } | null = null;
  private psMainPanel: PerfectScrollbar | null = null;
  private psSidebar: PerfectScrollbar | null = null;
  private desktopMediaQuery: MediaQueryList | null = null;
  private readonly onDesktopMediaChange = (e: MediaQueryListEvent): void => {
    this.syncPerfectScrollbar(e.matches);
  };
  private lastPoppedUrl: string | undefined;
  private yScrollStack: number[] = [];

  constructor( public location: Location, private router: Router) {}

  ngOnInit() {
      const elemMainPanel = <HTMLElement>document.querySelector('.main-panel');
      const elemSidebar = <HTMLElement>document.querySelector('.sidebar .sidebar-wrapper');

      this.desktopMediaQuery = window.matchMedia('(min-width: 960px)');
      this.syncPerfectScrollbar(this.desktopMediaQuery.matches);
      if (this.desktopMediaQuery.addEventListener) {
        this.desktopMediaQuery.addEventListener('change', this.onDesktopMediaChange);
      } else if (this.desktopMediaQuery.addListener) {
        this.desktopMediaQuery.addListener(this.onDesktopMediaChange);
      }

      this.locationSub = this.location.subscribe((ev:PopStateEvent) => {
          this.lastPoppedUrl = ev.url;
      }) as { unsubscribe: () => void };
      this.router.events.pipe(takeUntil(this.destroy$)).subscribe((event:any) => {
          if (event instanceof NavigationStart) {
             if (event.url != this.lastPoppedUrl)
                 this.yScrollStack.push(window.scrollY);
         } else if (event instanceof NavigationEnd) {
             if (event.url == this.lastPoppedUrl) {
                 this.lastPoppedUrl = undefined;
                 window.scrollTo(0, this.yScrollStack.pop() ?? 0);
             } else
                 window.scrollTo(0, 0);
         }
      });
      this.router.events.pipe(
        filter(event => event instanceof NavigationEnd),
        takeUntil(this.destroy$)
      ).subscribe(() => {
           if (elemMainPanel) elemMainPanel.scrollTop = 0;
           if (elemSidebar) elemSidebar.scrollTop = 0;
      });

      const window_width = $(window).width() ?? 0;
      let $sidebar = $('.sidebar');
      let $sidebar_responsive = $('body > .navbar-collapse');
      let $sidebar_img_container = $sidebar.find('.sidebar-background');


      if(window_width > 767){
          if($('.fixed-plugin .dropdown').hasClass('show-dropdown')){
              $('.fixed-plugin .dropdown').addClass('open');
          }

      }

      $('.fixed-plugin a').on('click.adminLayout', function(event){
        // Alex if we click on switch, stop propagation of the event, so the dropdown will not be hide, otherwise we set the  section active
          if($(this).hasClass('switch-trigger')){
              if(event.stopPropagation){
                  event.stopPropagation();
              }
              else if(window.event){
                 window.event.cancelBubble = true;
              }
          }
      });

      $('.fixed-plugin .badge').on('click.adminLayout', function(){
          let $full_page_background = $('.full-page-background');


          $(this).siblings().removeClass('active');
          $(this).addClass('active');

          var new_color = $(this).data('color');

          if($sidebar.length !== 0){
              $sidebar.attr('data-color', new_color);
          }

          if($sidebar_responsive.length != 0){
              $sidebar_responsive.attr('data-color',new_color);
          }
      });

      $('.fixed-plugin .img-holder').on('click.adminLayout', function(){
          let $full_page_background = $('.full-page-background');

          $(this).parent('li').siblings().removeClass('active');
          $(this).parent('li').addClass('active');


          var new_image = $(this).find("img").attr('src');

          if($sidebar_img_container.length !=0 ){
              $sidebar_img_container.fadeOut('fast', function(){
                 $sidebar_img_container.css('background-image','url("' + new_image + '")');
                 $sidebar_img_container.fadeIn('fast');
              });
          }

          if($full_page_background.length != 0){

              $full_page_background.fadeOut('fast', function(){
                 $full_page_background.css('background-image','url("' + new_image + '")');
                 $full_page_background.fadeIn('fast');
              });
          }

          if($sidebar_responsive.length != 0){
              $sidebar_responsive.css('background-image','url("' + new_image + '")');
          }
      });
  }
  ngAfterViewInit() {
      this.runOnRouteChange();
  }
  isMaps(path: string){
      var titlee = this.location.prepareExternalUrl(this.location.path());
      titlee = titlee.slice( 1 );
      if(path == titlee){
          return false;
      }
      else {
          return true;
      }
  }
  runOnRouteChange(): void {
    if (window.matchMedia(`(min-width: 960px)`).matches && !this.isMac()) {
      const elemMainPanel = <HTMLElement>document.querySelector('.main-panel');
      if (elemMainPanel) {
        if (!this.psMainPanel) {
          this.psMainPanel = new PerfectScrollbar(elemMainPanel);
        } else {
          this.psMainPanel.update();
        }
      }
    }
  }
  private syncPerfectScrollbar(isDesktop: boolean): void {
    const body = document.getElementsByTagName('body')[0];
    const isWindows = navigator.platform.indexOf('Win') > -1;
    const elemMainPanel = <HTMLElement>document.querySelector('.main-panel');
    const elemSidebar = <HTMLElement>document.querySelector('.sidebar .sidebar-wrapper');

    if (isDesktop && !this.isMac()) {
      if (body && isWindows && !body.classList.contains('sidebar-mini')) {
        body.classList.add('perfect-scrollbar-on');
      }
      if (elemMainPanel && !this.psMainPanel) {
        this.psMainPanel = new PerfectScrollbar(elemMainPanel);
      }
      if (elemSidebar && !this.psSidebar) {
        this.psSidebar = new PerfectScrollbar(elemSidebar);
      }
    } else {
      body?.classList.remove('perfect-scrollbar-on');
      this.psMainPanel?.destroy();
      this.psMainPanel = null;
      this.psSidebar?.destroy();
      this.psSidebar = null;
    }
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    if (this.desktopMediaQuery) {
      if (this.desktopMediaQuery.removeEventListener) {
        this.desktopMediaQuery.removeEventListener('change', this.onDesktopMediaChange);
      } else if (this.desktopMediaQuery.removeListener) {
        this.desktopMediaQuery.removeListener(this.onDesktopMediaChange);
      }
      this.desktopMediaQuery = null;
    }
    this.locationSub?.unsubscribe();
    this.locationSub = null;
    this.psMainPanel?.destroy();
    this.psMainPanel = null;
    this.psSidebar?.destroy();
    this.psSidebar = null;
    $('.fixed-plugin a, .fixed-plugin .badge, .fixed-plugin .img-holder').off('.adminLayout');
  }
  isMac(): boolean {
      let bool = false;
      if (navigator.platform.toUpperCase().indexOf('MAC') >= 0 || navigator.platform.toUpperCase().indexOf('IPAD') >= 0) {
          bool = true;
      }
      return bool;
  }

}
