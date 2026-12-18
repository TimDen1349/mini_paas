// components/task-form/task-form.component.ts
import { Component, inject, OnInit, signal, DestroyRef } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators, AbstractControl, ValidationErrors } from '@angular/forms';
import { Router } from '@angular/router';
import { TaskService } from '../../services/task.service';
import { CreateTaskDto, TaskType } from '../../models/task.model';
import { DeploymentSnapshot } from '../../models/cluster-event.model';
import { Observable, of } from 'rxjs';
import { catchError, map } from 'rxjs/operators';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

@Component({
  selector: 'app-task-form',
  standalone: true,
  imports: [ReactiveFormsModule],
  templateUrl: './task-form.html',
  styleUrl: './task-form.css',
})
export class TaskFormComponent implements OnInit {
  private fb = inject(FormBuilder);
  private taskService = inject(TaskService);
  private router = inject(Router);
  private destroyRef = inject(DestroyRef);
  readonly deployments = signal<DeploymentSnapshot[]>([]);

  form = this.fb.nonNullable.group({
    type: ['deploy' as TaskType, [Validators.required]],
    name: [
      '',
      [Validators.required, Validators.maxLength(63), Validators.pattern(/^[a-z0-9]([-a-z0-9]*[a-z0-9])?$/)],
      [this.nameTakenValidator.bind(this)],
    ],
    image: ['nginx:1.27', [Validators.required, Validators.maxLength(255)]],
    replicas: [1, [Validators.required, Validators.min(1), Validators.max(100)]],
    port: [80, [Validators.required, Validators.min(1), Validators.max(65535)]],
  });

  ngOnInit(): void {
    this.taskService.getDeployments().subscribe({
      next: (data) => this.deployments.set(data),
      error: (err) => console.error('Failed to load deployments', err),
    });

    this.form.controls.type.valueChanges
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe((type) => {
      const nameControl = this.form.controls.name;
      const imageControl = this.form.controls.image;
      const replicasControl = this.form.controls.replicas;

      nameControl.reset('');
      nameControl.clearAsyncValidators();
      nameControl.setValidators([Validators.required, Validators.maxLength(63), Validators.pattern(/^[a-z0-9]([-a-z0-9]*[a-z0-9])?$/)]);
      const portControl = this.form.controls.port;
      if (type === 'deploy') {
        nameControl.setAsyncValidators([this.nameTakenValidator.bind(this)]);
        imageControl.setValidators([Validators.required, Validators.maxLength(255)]);
        replicasControl.setValidators([Validators.required, Validators.min(1), Validators.max(100)]);
      } else if (type === 'scale') {
        imageControl.clearValidators();
        replicasControl.setValidators([Validators.required, Validators.min(1), Validators.max(100)]);
      } else if (type === 'update') {
        imageControl.setValidators([Validators.required, Validators.maxLength(255)]);
        replicasControl.clearValidators();
      } else if (type === 'delete') {
        imageControl.clearValidators();
        replicasControl.clearValidators();
      }
      if (type === 'deploy') {
	portControl.setValidators([Validators.required, Validators.min(1), Validators.max(65535)]);
      } else {
  	portControl.clearValidators();
      }
      portControl.updateValueAndValidity();

      nameControl.updateValueAndValidity();
      imageControl.updateValueAndValidity();
      replicasControl.updateValueAndValidity();
    });
  }

private nameTakenValidator(control: AbstractControl): Observable<ValidationErrors | null> {
  if (this.form?.controls.type.value !== 'deploy') return of(null);
  const value = (control.value ?? '').trim();
  if (!value) return of(null);

  return this.taskService.deploymentExists(value).pipe(
    map((res) => (res.exists ? { nameTaken: true } : null)),
    catchError(() => of(null)),
  );
}

  submit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    const raw = this.form.getRawValue();
    const payload: Record<string, unknown> = { name: raw.name };

    if (raw.type === 'deploy') {
      payload['image'] = raw.image;
      payload['replicas'] = raw.replicas;
      payload['port'] = raw.port;
    } else if (raw.type === 'scale') {
      payload['replicas'] = raw.replicas;
    } else if (raw.type === 'update') {
      payload['image'] = raw.image;
    }

    const dto: CreateTaskDto = {
      type: raw.type,
      payload,
    };

    this.taskService.enqueue(dto).subscribe({
      next: () => this.router.navigate(['/dashboard']),
      error: (err) => console.error('Failed to enqueue task', err),
    });
  }
}
