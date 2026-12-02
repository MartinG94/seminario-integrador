import {
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  ViewChild,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

export type TabMisDocumentos = 'expedientes' | 'convocatorias';

@Component({
  selector: 'app-mis-documentos',
  templateUrl: './mis-documentos.component.html',
  styleUrls: ['./mis-documentos.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MisDocumentosComponent implements OnInit, OnDestroy {
  @ViewChild('tabExpBtn') private tabExpBtn?: ElementRef<HTMLButtonElement>;
  @ViewChild('tabConvBtn') private tabConvBtn?: ElementRef<HTMLButtonElement>;

  tabActiva: TabMisDocumentos = 'expedientes';

  private readonly destroy$ = new Subject<void>();

  constructor(
    private readonly route: ActivatedRoute,
    private readonly router: Router,
    private readonly cdr: ChangeDetectorRef
  ) {}

  ngOnInit(): void {
    this.route.data.pipe(takeUntil(this.destroy$)).subscribe((data) => {
      if (data?.tab === 'convocatorias' || this.router.url.includes('mis-convocatorias')) {
        this.tabActiva = 'convocatorias';
      } else {
        this.tabActiva = 'expedientes';
      }
      this.cdr.markForCheck();
    });
  }

  ngOnDestroy(): void {
    this.destroy$.next();
    this.destroy$.complete();
  }

  seleccionarTab(tab: TabMisDocumentos): void {
    this.tabActiva = tab;
    this.cdr.markForCheck();
  }

  onTabKeydown(event: KeyboardEvent): void {
    let destino: TabMisDocumentos | null = null;
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      destino = this.tabActiva === 'expedientes' ? 'convocatorias' : 'expedientes';
    } else if (event.key === 'Home') {
      destino = 'expedientes';
    } else if (event.key === 'End') {
      destino = 'convocatorias';
    }
    if (!destino) {
      return;
    }
    event.preventDefault();
    this.seleccionarTab(destino);
    const targetBtn = destino === 'expedientes' ? this.tabExpBtn : this.tabConvBtn;
    targetBtn?.nativeElement.focus();
  }

  irAMisExpedientes(_expedienteId?: number): void {
    this.tabActiva = 'expedientes';
    this.cdr.markForCheck();
  }
}
