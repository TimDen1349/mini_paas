// register.component.ts
import { Component, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators, AbstractControl, ValidationErrors } from '@angular/forms';
import { AuthService } from '../../services/auth.service';
import { Router, RouterLink } from '@angular/router';
import { Observable, of, map, catchError } from 'rxjs';

@Component({
  selector: 'app-register',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './register.html',
  styleUrl: './register.css',
})
export class RegisterComponent {
  private fb = inject(FormBuilder);
  private authService = inject(AuthService);
  private router = inject(Router);

  form = this.fb.nonNullable.group({
    username: ['', [Validators.required, Validators.minLength(3),Validators.maxLength(30), Validators.pattern(/^[a-zA-Z0-9_-]+$/)]],
    email: ['', [Validators.required, Validators.email, Validators.maxLength(254)], [this.emailTakenValidator.bind(this)]],
    password: ['', [Validators.required, Validators.minLength(8), Validators.maxLength(128)]],
    confirm_password: ['', [Validators.required, Validators.maxLength(128)]],
  }, { validators: this.passwordMatchValidator });

  passwordMatchValidator(group: AbstractControl): ValidationErrors | null {
    const pass = group.get('password')?.value;
    const confirm = group.get('confirm_password')?.value;
    return pass === confirm ? null : { passwordsMismatch: true };
  }

  private emailTakenValidator(control: AbstractControl): Observable<ValidationErrors | null> {
    if (!control.value) return of(null);
    
    return this.authService.checkEmailExists(control.value).pipe(
      map(res => res.exists ? { emailTaken: true } : null),
      catchError(() => of(null)) // При ошибке сети не блокируем ввод
    );
  }

  submit() {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.authService.register(this.form.getRawValue()).subscribe({
      next: () => {
        alert('Регистрация успешна! Кластер создается в фоне. Теперь вы можете войти.');
        this.router.navigate(['/login']);
      },
      error: (err) => alert('Ошибка регистрации: ' + (err.error?.detail || 'Неизвестная ошибка')),
    });
  }
}