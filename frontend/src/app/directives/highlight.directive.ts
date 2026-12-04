// directives/highlight.directive.ts
import { Directive, ElementRef, Input, OnChanges, inject } from '@angular/core';
import { TaskStatus } from '../models/task.model';

@Directive({
  selector: '[appHighlight]',
  standalone: true,
})
export class HighlightDirective implements OnChanges {
  @Input('appHighlight') status: TaskStatus = 'pending';
  private el = inject(ElementRef<HTMLElement>);

  ngOnChanges(): void {
    const color =
      this.status === 'done'
        ? '#e6ffe6'
        : this.status === 'failed'
          ? '#ffe6e6'
          : this.status === 'processing'
            ? '#fff8e1'
            : 'transparent';
    this.el.nativeElement.style.backgroundColor = color;
  }
}