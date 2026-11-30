<?php

use Illuminate\Support\Facades\Route;
use App\Http\Controllers\HomeController;
use App\Http\Controllers\ManualDataController;
use App\Http\Controllers\CalculatedDataController;
use Laravel\Socialite\Facades\Socialite;


Auth::routes();
        Route::get('/',[HomeController::class, 'homepage'])->name('homepage');
            Route::group(['middleware' => 'auth'], function(){
                Route::get('/dashboard', [App\Http\Controllers\HomeController::class, 'index'])->name('home');
            
                //Manual
                Route::group(['prefix' => 'manual', 'as' => 'manual.'], function(){
                    Route::get('/input', [ManualDataController::class, 'input'])->name('input');
                    Route::post('/save', [ManualDataController::class, 'save'])->name('save');
                    Route::get('/{id}/calibration', [ManualDataController::class, 'calibration'])->name('calibration');
                    Route::get('/{id}/video', [ManualDataController::class, 'video'])->name('video');
                    Route::get('/{id}/pose-preview', [ManualDataController::class, 'posePreview'])->name('pose_preview');
                    Route::get('/{id}/frame-timestamps', [ManualDataController::class, 'frameTimestamps'])->name('frame_timestamps');
                    Route::post('/{id}/add/point',[ManualDataController::class, 'add_point'])->name('add_point');
                    Route::get('/{id}/detail', [ManualDataController::class, 'detail'])->name('detail');
                    Route::post('/{id}/input/detail', [ManualDataController::class, 'input_detail'])->name('input_detail');
                });
            
                //Calcurated
                Route::group(['prefix' => 'calculated', 'as' => 'calculated.'], function(){
                    Route::post('/{id}/analysis', [CalculatedDataController::class, 'analysis'])->name('analysis');
                    Route::get('/{id}/result', [CalculatedDataController::class, 'show'])->name('show');
                    Route::get('/{id}/pose-preview', [CalculatedDataController::class, 'posePreview'])->name('pose_preview');
                });
            });
