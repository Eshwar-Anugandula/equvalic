/**
 * Conversion Animation Module
 * Shows engaging, interactive messages during COBOL to Java conversion
 */

class ConversionAnimation {
    constructor() {
        this.currentStage = 0;
        this.animationElement = null;
        this.stages = [
            {
                icon: '📖',
                targetIcon: '🔍',
                message: 'Reading COBOL Code',
                submessage: 'Analyzing your legacy COBOL programs...',
                funFact: '💡 COBOL was created in 1959 and still powers 95% of ATM transactions!'
            },
            {
                icon: '🔍',
                targetIcon: '🌳',
                message: 'Parsing Syntax',
                submessage: 'Building Abstract Syntax Tree (AST)...',
                funFact: '🎯 COBOL has over 500 reserved words - we understand them all!'
            },
            {
                icon: '🌳',
                targetIcon: '🔗',
                message: 'Analyzing Dependencies',
                submessage: 'Resolving copybooks and program relationships...',
                funFact: '📚 Copybooks are like COBOL\'s version of header files!'
            },
            {
                icon: '🔗',
                targetIcon: '🧠',
                message: 'Understanding Logic',
                submessage: 'Extracting business rules and data flows...',
                funFact: '🤖 Our AI understands COBOL logic patterns from decades of code!'
            },
            {
                icon: '🧠',
                targetIcon: '⚙️',
                message: 'Generating Java Code',
                submessage: 'Creating modern Java classes and methods...',
                funFact: '☕ Java was released in 1995 - 36 years after COBOL!'
            },
            {
                icon: '⚙️',
                targetIcon: '🏗️',
                message: 'Building Project Structure',
                submessage: 'Creating Maven modules and dependencies...',
                funFact: '🏗️ We generate Spring Boot microservices from your COBOL programs!'
            },
            {
                icon: '🏗️',
                targetIcon: '✅',
                message: 'Validating Code',
                submessage: 'Running Maven compilation and tests...',
                funFact: '🧪 We ensure your converted code compiles and runs correctly!'
            },
            {
                icon: '✅',
                targetIcon: '🎉',
                message: 'Conversion Complete!',
                submessage: 'Your COBOL code is now modern Java!',
                funFact: '🚀 Ready to deploy to the cloud!'
            }
        ];
        
        this.filesProcessed = 0;
        this.totalFiles = 0;
        this.startTime = null;
    }

    show(totalFiles = 0) {
        this.totalFiles = totalFiles;
        this.filesProcessed = 0;
        this.currentStage = 0;
        this.startTime = Date.now();
        
        // Create animation element
        this.animationElement = document.createElement('div');
        this.animationElement.className = 'conversion-animation';
        this.animationElement.innerHTML = `
            <div class="conversion-animation-content">
                <div class="conversion-stage-indicator">
                    <div class="stage-icon" id="stage-icon-from">📖</div>
                    <div class="stage-arrow">→</div>
                    <div class="stage-icon" id="stage-icon-to">🔍</div>
                </div>
                
                <div class="conversion-message" id="conversion-message">
                    Reading COBOL Code
                </div>
                
                <div class="conversion-submessage" id="conversion-submessage">
                    Analyzing your legacy COBOL programs...
                </div>
                
                <div class="conversion-progress-bar">
                    <div class="conversion-progress-fill" id="conversion-progress-fill" style="width: 0%"></div>
                </div>
                
                <div class="conversion-stats">
                    <div class="conversion-stat">
                        <span class="conversion-stat-value" id="stat-files">0</span>
                        <span class="conversion-stat-label">Files Processed</span>
                    </div>
                    <div class="conversion-stat">
                        <span class="conversion-stat-value" id="stat-stage">1/8</span>
                        <span class="conversion-stat-label">Current Stage</span>
                    </div>
                    <div class="conversion-stat">
                        <span class="conversion-stat-value" id="stat-time">0s</span>
                        <span class="conversion-stat-label">Elapsed Time</span>
                    </div>
                </div>
                
                <div class="conversion-fun-facts">
                    <div class="fun-fact-icon">💡</div>
                    <div class="fun-fact-text" id="fun-fact-text">
                        COBOL was created in 1959 and still powers 95% of ATM transactions!
                    </div>
                </div>
            </div>
        `;
        
        document.body.appendChild(this.animationElement);
        
        // Start stage progression
        this.startStageProgression();
        
        // Start time counter
        this.startTimeCounter();
    }

    startStageProgression() {
        // Progress through stages automatically
        this.stageInterval = setInterval(() => {
            if (this.currentStage < this.stages.length - 1) {
                this.currentStage++;
                this.updateStage();
            }
        }, 3000); // Change stage every 3 seconds
    }

    startTimeCounter() {
        this.timeInterval = setInterval(() => {
            const elapsed = Math.floor((Date.now() - this.startTime) / 1000);
            const timeEl = document.getElementById('stat-time');
            if (timeEl) {
                timeEl.textContent = `${elapsed}s`;
            }
        }, 1000);
    }

    updateStage() {
        const stage = this.stages[this.currentStage];
        
        // Update icons with animation
        const iconFrom = document.getElementById('stage-icon-from');
        const iconTo = document.getElementById('stage-icon-to');
        if (iconFrom && iconTo) {
            iconFrom.style.animation = 'none';
            iconTo.style.animation = 'none';
            setTimeout(() => {
                iconFrom.textContent = stage.icon;
                iconTo.textContent = stage.targetIcon;
                iconFrom.style.animation = 'bounce 1s ease-in-out infinite';
                iconTo.style.animation = 'bounce 1s ease-in-out infinite 0.5s';
            }, 10);
        }
        
        // Update message with fade effect
        const messageEl = document.getElementById('conversion-message');
        const submessageEl = document.getElementById('conversion-submessage');
        if (messageEl && submessageEl) {
            messageEl.style.animation = 'none';
            submessageEl.style.animation = 'none';
            setTimeout(() => {
                messageEl.textContent = stage.message;
                submessageEl.textContent = stage.submessage;
                messageEl.style.animation = 'fadeInUp 0.5s ease';
                submessageEl.style.animation = 'fadeInUp 0.5s ease 0.2s both';
            }, 10);
        }
        
        // Update fun fact
        const funFactEl = document.getElementById('fun-fact-text');
        if (funFactEl) {
            funFactEl.style.animation = 'none';
            setTimeout(() => {
                funFactEl.textContent = stage.funFact;
                funFactEl.style.animation = 'fadeInUp 0.5s ease';
            }, 10);
        }
        
        // Update progress
        const progress = ((this.currentStage + 1) / this.stages.length) * 100;
        const progressFill = document.getElementById('conversion-progress-fill');
        if (progressFill) {
            progressFill.style.width = `${progress}%`;
        }
        
        // Update stage counter
        const stageEl = document.getElementById('stat-stage');
        if (stageEl) {
            stageEl.textContent = `${this.currentStage + 1}/${this.stages.length}`;
        }
    }

    updateFilesProcessed(count) {
        this.filesProcessed = count;
        const filesEl = document.getElementById('stat-files');
        if (filesEl) {
            filesEl.textContent = this.totalFiles > 0 
                ? `${count}/${this.totalFiles}` 
                : count;
        }
    }

    complete(result) {
        // Jump to final stage
        if (this.stageInterval) {
            clearInterval(this.stageInterval);
        }
        
        this.currentStage = this.stages.length - 1;
        this.updateStage();
        
        // Update final stats
        if (result.files_processed) {
            this.updateFilesProcessed(result.files_processed);
        }
        
        // Show completion for 2 seconds before hiding
        setTimeout(() => {
            this.hide();
        }, 2000);
    }

    hide() {
        if (this.stageInterval) {
            clearInterval(this.stageInterval);
        }
        if (this.timeInterval) {
            clearInterval(this.timeInterval);
        }
        
        if (this.animationElement) {
            this.animationElement.style.animation = 'fadeOut 0.3s ease';
            setTimeout(() => {
                if (this.animationElement && this.animationElement.parentNode) {
                    this.animationElement.parentNode.removeChild(this.animationElement);
                }
                this.animationElement = null;
            }, 300);
        }
    }

    setStage(stageIndex) {
        if (stageIndex >= 0 && stageIndex < this.stages.length) {
            this.currentStage = stageIndex;
            this.updateStage();
        }
    }
}

// Add fadeOut animation to CSS if not present
if (!document.querySelector('style[data-conversion-animation]')) {
    const style = document.createElement('style');
    style.setAttribute('data-conversion-animation', 'true');
    style.textContent = `
        @keyframes fadeOut {
            from { opacity: 1; }
            to { opacity: 0; }
        }
    `;
    document.head.appendChild(style);
}

// Export for use in app.js
window.ConversionAnimation = ConversionAnimation;
