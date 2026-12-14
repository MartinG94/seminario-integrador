import { Directive, ElementRef, NgZone, OnDestroy, OnInit } from '@angular/core';

/**
 * Detiene la propagación de eventos wheel y touchmove fuera de NgZone y con listeners pasivos,
 * preservando exactamente el aislamiento del scroll en modales sin disparar Change Detection
 * de Angular en cada frame de desplazamiento.
 */
@Directive({
  selector: '[appStopScrollPropagation]'
})
export class StopScrollPropagationDirective implements OnInit, OnDestroy {
  private readonly stopHandler = (event: Event): void => {
    event.stopPropagation();
  };

  constructor(
    private elementRef: ElementRef<HTMLElement>,
    private ngZone: NgZone
  ) {}

  ngOnInit(): void {
    const el = this.elementRef.nativeElement;
    this.ngZone.runOutsideAngular(() => {
      el.addEventListener('wheel', this.stopHandler, { passive: true });
      el.addEventListener('touchmove', this.stopHandler, { passive: true });
    });
  }

  ngOnDestroy(): void {
    const el = this.elementRef.nativeElement;
    el.removeEventListener('wheel', this.stopHandler);
    el.removeEventListener('touchmove', this.stopHandler);
  }
}
