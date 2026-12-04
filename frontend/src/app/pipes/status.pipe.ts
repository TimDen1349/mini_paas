// pipes/status.pipe.ts
import { Pipe, PipeTransform } from '@angular/core';
import { TaskStatus } from '../models/task.model';

@Pipe({
  name: 'status',
  standalone: true,
  pure: true,
})
export class StatusPipe implements PipeTransform {
  private readonly labels: Record<TaskStatus, string> = {
    pending: 'В очереди',
    processing: 'Выполняется',
    done: 'Готово',
    failed: 'Ошибка',
  };

  transform(value: TaskStatus): string {
    return this.labels[value] ?? value;
  }
}