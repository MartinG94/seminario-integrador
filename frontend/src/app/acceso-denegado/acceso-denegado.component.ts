import { AfterViewInit, Component, ElementRef, ViewChild } from '@angular/core';

@Component({
  selector: 'app-acceso-denegado',
  templateUrl: './acceso-denegado.component.html',
  styleUrls: ['./acceso-denegado.component.css']
})
export class AccesoDenegadoComponent implements AfterViewInit {
  @ViewChild('headingRef') headingRef?: ElementRef<HTMLHeadingElement>;

  ngAfterViewInit(): void {
    this.headingRef?.nativeElement?.focus();
  }
}
