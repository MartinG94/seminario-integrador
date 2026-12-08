import { Component, OnInit, OnDestroy, AfterViewInit } from '@angular/core';
import { Location, PopStateEvent } from '@angular/common';
import { Router, NavigationEnd, NavigationStart } from '@angular/router';
import * as $ from "jquery";
import { Subject, fromEvent } from 'rxjs';
import { filter, takeUntil } from 'rxjs/operators';

@Component({
  selector: 'app-admin-layout',
  templateUrl: './admin-layout.component.html',
  styleUrls: ['./admin-layout.component.scss']
})
export class AdminLayoutComponent implements OnInit, AfterViewInit, OnDestroy {
  private readonly destroy$ = new Subject<void>();
  private locationSub: { unsubscribe: () => void } | null = null;
  private resizeObserver: ResizeObserver | null = null;
  private lastPoppedUrl: string | undefined;
  private yScrollStack: number[] = [];

  constructor( public location: Location, private router: Router) {}

  ngOnInit() {
      const body = document.getElementsByTagName('body')[0];
      if (body) {
          body.classList.remove('perfect-scrollbar-on', 'perfect-scrollbar-off');
      }

      const elemMainPanel = <HTMLElement>document.querySelector('.main-panel');
      const elemSidebar = <HTMLElement>document.querySelector('.sidebar .sidebar-wrapper');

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
           const panel = <HTMLElement>document.querySelector('.main-panel') || elemMainPanel;
           const sidebar = <HTMLElement>document.querySelector('.sidebar .sidebar-wrapper') || elemSidebar;
           if (panel) panel.scrollTop = 0;
           if (sidebar) sidebar.scrollTop = 0;
      });

      fromEvent(window, 'resize')
        .pipe(takeUntil(this.destroy$))
        .subscribe(() => {
          this.sincronizarScrollTrasRedimension();
        });

      this.observarRedimensionPanel();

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
    this.observarRedimensionPanel();
    this.sincronizarScrollTrasRedimension();
  }

  private observarRedimensionPanel(): void {
    if (this.resizeObserver || typeof ResizeObserver === 'undefined') {
      return;
    }
    const elemMainPanel = <HTMLElement>document.querySelector('.main-panel');
    if (elemMainPanel) {
      this.resizeObserver = new ResizeObserver(() => {
        this.sincronizarScrollTrasRedimension();
      });
      this.resizeObserver.observe(elemMainPanel);
    }
  }

  sincronizarScrollTrasRedimension(): void {
    const elemMainPanel = <HTMLElement>document.querySelector('.main-panel');
    if (elemMainPanel) {
      const maxScrollTop = Math.max(0, elemMainPanel.scrollHeight - elemMainPanel.clientHeight);
      if (elemMainPanel.scrollTop > maxScrollTop) {
        elemMainPanel.scrollTop = maxScrollTop;
      }
    }

    if (window.scrollY > 0 || document.documentElement.scrollTop > 0) {
      window.scrollTo(0, 0);
      document.documentElement.scrollTop = 0;
    }
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
    this.locationSub?.unsubscribe();
    this.locationSub = null;
    this.resizeObserver?.disconnect();
    this.resizeObserver = null;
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
